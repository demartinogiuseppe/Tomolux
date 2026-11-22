"""Pixel decoding with crash isolation.

pydicom tries the installed decoder plugins in turn. Most of them report a corrupt
stream as a Python exception, but GDCM can abort the whole process on malformed
JPEG-LS / JPEG 2000 data (an uncaught C++ exception ends in ``std::terminate``), which
would close the viewer without a message. Fuzzing found such inputs.

So the in-process plugins are tried first, and GDCM, the last resort, runs in a
separate worker process: if it crashes, only the worker dies, the file is rejected
with an error and a new worker is started for the next file.
"""

from __future__ import annotations

import io
import multiprocessing
import threading
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from concurrent.futures.process import BrokenProcessPool

import numpy as np
from pydicom.dataset import Dataset

ISOLATED_PLUGINS = ("gdcm",)
ISOLATED_TIMEOUT = 120.0  # seconds

_lock = threading.Lock()
_pool: ProcessPoolExecutor | None = None


class DecoderCrash(RuntimeError):
    """A decoder crashed or hung on this data (the application itself is unaffected)."""


def _transfer_syntax(ds: Dataset):
    meta = getattr(ds, "file_meta", None)
    return meta.get("TransferSyntaxUID") if meta is not None else None


def pixel_array(ds: Dataset) -> np.ndarray:
    """Like ``ds.pixel_array`` (YBR converted to RGB), with GDCM isolated."""
    from pydicom.pixels import get_decoder

    ts = _transfer_syntax(ds)
    try:
        decoder = get_decoder(ts) if ts is not None else None
    except NotImplementedError:
        decoder = None
    if decoder is None or decoder.is_native:
        photometric = str(ds.get("PhotometricInterpretation", ""))
        if decoder is not None and photometric.startswith("YBR") and int(ds.get("NumberOfFrames", 1) or 1) > 1:
            return _native_ybr_to_rgb(ds, decoder)
        return ds.pixel_array  # uncompressed (or unsupported: pydicom raises the error)

    available = decoder.available_plugins
    errors: list[str] = []
    for plugin in available:
        if plugin in ISOLATED_PLUGINS:
            continue
        try:
            return decoder.as_array(ds, decoding_plugin=plugin)[0]
        except Exception as exc:  # noqa: BLE001 - try the next plugin
            errors.append(f"{plugin}: {exc}")
    for plugin in ISOLATED_PLUGINS:
        if plugin in available:
            try:
                return _isolated(ds, plugin)
            except DecoderCrash as exc:
                errors.append(f"{plugin}: {exc}")
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{plugin}: {exc}")
    if not errors:
        raise RuntimeError(f"no decoder available for {getattr(ts, 'name', ts)}")
    raise RuntimeError("Unable to decode the pixel data: " + "; ".join(errors))


def _native_ybr_to_rgb(ds: Dataset, decoder) -> np.ndarray:
    """Uncompressed YBR cine to RGB one frame at a time.

    ``ds.pixel_array`` converts all frames at once through float intermediates: about
    8 bytes per sample, so a 250 MB contrast-ultrasound clip needed over 1 GB.
    """
    from pydicom.pixels import convert_color_space

    arr, meta = decoder.as_array(ds, as_rgb=False)
    photometric = str(meta.get("photometric_interpretation", ds.PhotometricInterpretation))
    if photometric.startswith("YBR") and arr.ndim == 4:
        for i in range(arr.shape[0]):
            arr[i] = convert_color_space(arr[i], photometric, "RGB")
    return arr


# --------------------------------------------------------------------------- worker process


def _decode_in_worker(data: bytes, plugin: str) -> np.ndarray:
    import pydicom
    from pydicom.pixels import get_decoder

    ds = pydicom.dcmread(io.BytesIO(data), force=True)
    return get_decoder(ds.file_meta.TransferSyntaxUID).as_array(ds, decoding_plugin=plugin)[0]


def _get_pool() -> ProcessPoolExecutor:
    global _pool
    if _pool is None:
        _pool = ProcessPoolExecutor(max_workers=1, mp_context=multiprocessing.get_context("spawn"))
    return _pool


def _reset_pool(kill: bool) -> None:
    global _pool
    pool, _pool = _pool, None
    if pool is None:
        return
    if kill:
        for proc in list(getattr(pool, "_processes", {}).values()):
            proc.kill()
    pool.shutdown(wait=False, cancel_futures=True)


def _isolated(ds: Dataset, plugin: str) -> np.ndarray:
    buf = io.BytesIO()
    ds.save_as(buf, enforce_file_format=False)
    return run_isolated(_decode_in_worker, buf.getvalue(), plugin)


def run_isolated(func, *args, timeout: float = ISOLATED_TIMEOUT):
    """Run ``func(*args)`` in the worker process; a crash or a hang raises DecoderCrash."""
    with _lock:  # one isolated call at a time; the worker is reused between files
        try:
            return _get_pool().submit(func, *args).result(timeout=timeout)
        except BrokenProcessPool:
            _reset_pool(kill=False)
            raise DecoderCrash("the decoder crashed on this data") from None
        except FutureTimeout:
            _reset_pool(kill=True)
            raise DecoderCrash("the decoder did not finish in time") from None


def shutdown() -> None:
    with _lock:
        _reset_pool(kill=True)

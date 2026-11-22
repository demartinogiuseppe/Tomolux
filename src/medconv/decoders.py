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

# Grayscale JPEG decoded with libjpeg-turbo (through imagecodecs, BSD licences): 12-bit
# "JPEG Extended" and the lossless processes. pydicom's own plugins for these need the
# GPL-3.0 libjpeg 9, which the standalone apps do not include.
JPEG_EXTENDED = "1.2.840.10008.1.2.4.51"
JPEG_LOSSLESS = ("1.2.840.10008.1.2.4.57", "1.2.840.10008.1.2.4.70")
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

    errors: list[str] = []
    if _libjpeg_turbo_applies(ds, ts):
        try:
            return _libjpeg_turbo(ds)
        except Exception as exc:  # noqa: BLE001 - fall back to pydicom's plugins
            errors.append(f"libjpeg-turbo: {exc}")
    available = decoder.available_plugins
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


def _libjpeg_turbo_applies(ds: Dataset, ts) -> bool:
    if ts is None or int(ds.get("SamplesPerPixel", 1) or 1) != 1:
        return False
    if str(ts) == JPEG_EXTENDED:
        return int(ds.get("BitsStored", 8) or 8) > 8
    return str(ts) in JPEG_LOSSLESS


def jpeg_frame_size(data: bytes) -> tuple[int, int]:
    """(rows, columns) from the frame header (SOF) of a JPEG stream, without decoding it.

    Lets the caller reject a stream whose header promises a huge image before the decoder
    allocates memory for it. Raises ValueError when no frame header is found.
    """
    i, n = 2, len(data)
    if data[:2] != b"\xff\xd8":
        raise ValueError("not a JPEG stream")
    while i + 4 <= n:
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker == 0xFF:  # fill byte
            i += 1
            continue
        if marker in (0x01, 0xD8) or 0xD0 <= marker <= 0xD7:  # no length field
            i += 2
            continue
        length = int.from_bytes(data[i + 2 : i + 4], "big")
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC) and i + 9 <= n:
            return int.from_bytes(data[i + 5 : i + 7], "big"), int.from_bytes(data[i + 7 : i + 9], "big")
        if marker == 0xD9 or length < 2:
            break
        i += 2 + length
    raise ValueError("no JPEG frame header")


def _libjpeg_turbo(ds: Dataset) -> np.ndarray:
    """Decode grayscale 12-bit or lossless JPEG frames like ``ds.pixel_array`` would.

    Raises ImportError when imagecodecs is not installed (the caller then uses pydicom's
    plugins), or ValueError on corrupt or inconsistent data.
    """
    from imagecodecs import jpeg8_decode
    from pydicom.encaps import generate_frames

    nframes = int(ds.get("NumberOfFrames", 1) or 1)
    rows, cols = int(ds.Rows), int(ds.Columns)
    bits = int(ds.get("BitsStored", 16) or 16)
    signed = int(ds.get("PixelRepresentation", 0) or 0) == 1
    out = np.empty((nframes, rows, cols), np.int16 if signed else np.uint16)
    count = 0
    for i, fragment in enumerate(generate_frames(ds.PixelData, number_of_frames=nframes)):
        if i >= nframes:
            break
        h, w = jpeg_frame_size(bytes(fragment))
        if w != cols or h not in (rows, 0):  # height 0: given later in a DNL marker
            raise ValueError(f"frame {i}: JPEG header says {h}x{w}, the dataset {rows}x{cols}")
        frame = np.asarray(jpeg8_decode(fragment))
        if frame.shape != (rows, cols):
            raise ValueError(f"frame {i}: {frame.shape} instead of {(rows, cols)}")
        values = frame.astype(np.int32) & ((1 << bits) - 1)
        if signed:  # stored as two's complement in BitsStored bits
            values = np.where(values >= 1 << (bits - 1), values - (1 << bits), values)
        out[i] = values
        count += 1
    if count != nframes:
        raise ValueError(f"{count} frames instead of {nframes}")
    if int(ds.get("BitsAllocated", 16) or 16) == 8:
        out = out.astype(np.int8 if signed else np.uint8)
    return out[0] if nframes == 1 else out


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

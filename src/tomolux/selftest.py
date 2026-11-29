"""Installation self-test: ``tomolux selftest`` (and ``tomolux-view --self-test``).

Checks that every bundled component works in *this* installation, which matters most
for the standalone app, where a missing plugin or data file would otherwise surface
only when a user opens a particular kind of file. Uses synthetic data only.
"""

from __future__ import annotations

import os
import tempfile
import traceback
from collections.abc import Callable
from pathlib import Path

import numpy as np

Check = tuple[str, Callable[[Path], str]]


def _dicom(arr: np.ndarray, photometric: str = "MONOCHROME2", bits: int = 12):
    from pydicom.dataset import Dataset, FileMetaDataset
    from pydicom.uid import UID, ExplicitVRLittleEndian, generate_uid

    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = UID("1.2.840.10008.5.1.4.1.1.7")
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds = Dataset()
    ds.file_meta = meta
    ds.SOPClassUID, ds.SOPInstanceUID = meta.MediaStorageSOPClassUID, meta.MediaStorageSOPInstanceUID
    ds.SeriesInstanceUID, ds.StudyInstanceUID = generate_uid(), generate_uid()
    ds.Modality = "OT"
    ds.set_pixel_data(arr, photometric, bits)
    return ds


def _image() -> np.ndarray:
    y, x = np.mgrid[0:48, 0:64]
    return ((x * 37 + y * 53) % 4096).astype(np.uint16)


def _roundtrip(tmp: Path, ts_name: str) -> str:
    from pydicom import uid

    from .loader import load

    arr = _image()
    ds = _dicom(arr)
    ds.compress(getattr(uid, ts_name))
    path = tmp / f"{ts_name}.dcm"
    ds.save_as(path, enforce_file_format=True)
    series = load([path])[0]
    if not series or not np.array_equal(series[0].ensure_decoded()[0], arr.astype(np.float32)):
        raise AssertionError("decoded pixels differ")
    return "encode + decode exact"


def _decoders(_tmp: Path) -> str:
    from pydicom import uid
    from pydicom.pixels import get_decoder

    wanted = {
        "JPEGBaseline8Bit": {"pillow", "gdcm"},
        "JPEGLossless": {"gdcm"},
        "JPEGLSLossless": {"pyjpegls", "gdcm"},
        "JPEG2000Lossless": {"pylibjpeg", "gdcm"},
    }
    missing = []
    for name, plugins in wanted.items():
        have = set(get_decoder(getattr(uid, name)).available_plugins)
        if not plugins <= have:
            missing.append(f"{name}: {sorted(plugins - have)}")
    if missing:
        raise AssertionError("; ".join(missing))
    # 12-bit and lossless JPEG go through libjpeg-turbo: decode a real 12-bit stream
    from imagecodecs import jpeg8_decode, jpeg8_encode

    ramp = (np.arange(64 * 64, dtype=np.uint16).reshape(64, 64) % 4096).astype(np.uint16)
    if not np.array_equal(jpeg8_decode(jpeg8_encode(ramp, lossless=True, bitspersample=12)), ramp):
        raise AssertionError("libjpeg-turbo: 12-bit lossless round trip differs")
    return "pillow, pylibjpeg, gdcm, pyjpegls, libjpeg-turbo (12-bit, lossless) available"


def _isolated_decoder(_tmp: Path) -> str:
    """The worker process that runs GDCM must start, also inside the standalone app."""
    from pydicom import uid

    from .decoders import _isolated, run_isolated

    if run_isolated(abs, -1) != 1:
        raise AssertionError("worker process returned a wrong result")
    arr = _image()
    ds = _dicom(arr)
    ds.compress(uid.JPEGLSLossless)
    if not np.array_equal(_isolated(ds, "gdcm"), arr):
        raise AssertionError("GDCM in the worker process decoded wrong pixels")
    return "GDCM runs in a separate process"


def _jpeg_baseline(tmp: Path) -> str:
    import io

    from PIL import Image
    from pydicom.encaps import encapsulate
    from pydicom.uid import JPEGBaseline8Bit

    from .loader import load

    arr = np.zeros((32, 32, 3), np.uint8)
    arr[:, :16] = (200, 30, 30)
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, "JPEG", quality=95)
    ds = _dicom(np.zeros((32, 32, 3), np.uint8), "RGB", 8)
    ds.file_meta.TransferSyntaxUID = JPEGBaseline8Bit
    ds.PhotometricInterpretation = "YBR_FULL_422"
    ds.PixelData = encapsulate([buf.getvalue()])
    ds["PixelData"].VR = "OB"
    path = tmp / "jpeg.dcm"
    ds.save_as(path, enforce_file_format=True)
    frame = load([path])[0][0].ensure_decoded()[0]
    if not (frame[5, 5, 0] > 150 and frame[5, 25, 0] < 60):
        raise AssertionError("unexpected colours")
    return "colour JPEG decoded"


def _video(tmp: Path) -> str:
    from .video import VideoWriter, decode_video, read_gray16

    frames8 = [np.full((32, 48), v, np.uint8) for v in (0, 120, 240)]
    w = VideoWriter(tmp / "a.mp4", 48, 32, 10, "h264")
    for f in frames8:
        w.add(f)
    w.close()
    if decode_video(tmp / "a.mp4")[0].shape[0] != 3:
        raise AssertionError("H.264 round trip failed")
    frames_16 = [np.full((32, 48), v, np.uint16) for v in (0, 30000, 65535)]
    for codec, name in (("h265", "b.mp4"), ("ffv1", "c.mkv")):
        w = VideoWriter(tmp / name, 48, 32, 10, codec, sixteen_bit=True)
        for f16 in frames_16:
            w.add(f16)
        w.close()
    back = read_gray16(tmp / "c.mkv")
    if not all(np.array_equal(a, b) for a, b in zip(frames_16, back, strict=True)):
        raise AssertionError("FFV1 is not lossless")
    if read_gray16(tmp / "b.mp4").shape[0] != 3:
        raise AssertionError("H.265 round trip failed")
    return "H.264, H.265 10-bit, FFV1 16-bit lossless"


def _volumes(tmp: Path) -> str:
    import nibabel as nib
    import SimpleITK as sitk

    from .loader import load

    vol = np.arange(4 * 5 * 6, dtype=np.float32).reshape(4, 5, 6)
    nib.save(nib.Nifti1Image(vol, np.eye(4)), tmp / "v.nii.gz")
    sitk.WriteImage(sitk.GetImageFromArray(vol.astype(np.int16)), str(tmp / "v.nrrd"))
    series, _ = load([tmp / "v.nii.gz", tmp / "v.nrrd"])
    if sorted(s.num_frames for s in series) != [4, 6]:
        raise AssertionError(f"unexpected volumes: {[s.shape for s in series]}")
    from .export import export_series
    from .volume_export import VOLUME_FORMATS

    nifti = next(s for s in series if s.info.get("format") == "NIfTI")
    export_series(nifti, tmp / "vol", list(VOLUME_FORMATS))
    back, _ = load([tmp / "vol"])
    if len(back) != len(VOLUME_FORMATS) or any(not np.array_equal(np.asarray(b.frames), nifti.frames) for b in back):
        raise AssertionError("volume files do not give back the original values")
    return "NIfTI (nibabel), NRRD (SimpleITK); volume export: " + ", ".join(VOLUME_FORMATS)


def _locales(_tmp: Path) -> str:
    from .i18n import LANGUAGES, load_catalog

    sizes = {code: len(load_catalog(code)) for code in LANGUAGES if code != "en"}
    empty = [c for c, n in sizes.items() if n == 0]
    if empty:
        raise AssertionError(f"missing catalogues: {empty}")
    return ", ".join(f"{c} {n}" for c, n in sizes.items())


def _gui(tmp: Path) -> str:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ["TOMOLUX_SETTINGS"] = str(tmp / "settings.ini")  # never touch real settings
    from PySide6.QtWidgets import QApplication

    from .gui.app import MainWindow

    app = QApplication.instance() or QApplication([])
    path = tmp / "gui.dcm"
    _dicom(_image()).save_as(path, enforce_file_format=True)
    win = MainWindow()
    win.open_paths([path], wait=True)
    ok = win.series_count() == 1 and not win.view.item.pixmap().isNull()
    win.close()
    app.processEvents()
    if not ok:
        raise AssertionError("the player did not show the test image")
    from PySide6.QtCore import qVersion

    return f"Qt {qVersion()}, image displayed"


CHECKS: list[Check] = [
    ("decoder plugins", _decoders),
    ("RLE", lambda t: _roundtrip(t, "RLELossless")),
    ("JPEG-LS", lambda t: _roundtrip(t, "JPEGLSLossless")),
    ("JPEG 2000", lambda t: _roundtrip(t, "JPEG2000Lossless")),
    ("JPEG baseline", _jpeg_baseline),
    ("isolated decoder", _isolated_decoder),
    ("video (ffmpeg)", _video),
    ("NIfTI / NRRD", _volumes),
    ("translations", _locales),
]


def run(gui: bool = False, out=print) -> bool:
    """Run all checks, print one line each; returns True when everything passed."""
    from . import __version__

    checks = CHECKS + ([("player (Qt)", _gui)] if gui else [])
    out(f"Tomolux {__version__} self-test")
    ok = True
    with tempfile.TemporaryDirectory(prefix="tomolux_selftest_") as tmpdir:
        for i, (name, fn) in enumerate(checks):
            sub = Path(tmpdir) / str(i)
            sub.mkdir()
            try:
                detail = fn(sub)
                out(f"  OK    {name:<16} {detail}")
            except Exception as exc:  # noqa: BLE001 - report every failure
                ok = False
                out(f"  FAIL  {name:<16} {type(exc).__name__}: {exc}")
                if os.environ.get("TOMOLUX_DEBUG"):
                    traceback.print_exc()
    out("all checks passed" if ok else "some checks FAILED")
    return ok

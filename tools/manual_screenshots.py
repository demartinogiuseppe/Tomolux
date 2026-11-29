"""Regenerate the screenshots of the user manual (docs/manual/img) from synthetic data.

    QT_QPA_PLATFORM=offscreen python tools/manual_screenshots.py

Everything shown is generated here: a CT phantom and an ultrasound clip with a made-up
patient name in the burned-in header (masked by default, which is what the pictures show).
No real exam is used, so the pictures can live in the repository.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.sequence import Sequence
from pydicom.uid import CTImageStorage, ExplicitVRLittleEndian, generate_uid

OUT = Path(__file__).resolve().parents[1] / "docs" / "manual" / "img"
US_MF = "1.2.840.10008.5.1.4.1.1.3.1"


def _dataset(sop: str, modality: str, study: str, series: str) -> Dataset:
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = sop
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds = Dataset()
    ds.file_meta = meta
    ds.SOPClassUID, ds.SOPInstanceUID = sop, meta.MediaStorageSOPInstanceUID
    ds.StudyInstanceUID, ds.SeriesInstanceUID = study, series
    ds.Modality, ds.SeriesNumber = modality, 1
    ds.PatientName, ds.PatientID = "DEMO^PATIENT", "0000000"
    return ds


def ct_phantom(folder: Path) -> None:
    """60 axial slices of a simplified chest: body, lungs, heart, spine."""
    folder.mkdir(parents=True)
    n, h, w = 60, 256, 256
    z, y, x = np.mgrid[-1 : 1 : n * 1j, -1 : 1 : h * 1j, -1 : 1 : w * 1j]
    vol = np.full((n, h, w), -1000.0)
    body = (x / 0.85) ** 2 + (y / 0.65) ** 2 + (z / 1.1) ** 2 < 1
    vol[body] = 40
    for cx in (-0.38, 0.38):
        vol[((x - cx) / 0.3) ** 2 + (y / 0.42) ** 2 + (z / 0.9) ** 2 < 1] = -850
    vol[((x + 0.05) / 0.16) ** 2 + ((y + 0.1) / 0.14) ** 2 + (z / 0.6) ** 2 < 1] = 60
    vol[(x**2 + (y - 0.48) ** 2 < 0.07**2) & body] = 700
    vol += np.random.default_rng(0).normal(0, 12, vol.shape)
    study, series = generate_uid(), generate_uid()
    for k in range(n):
        ds = _dataset(CTImageStorage, "CT", study, series)
        ds.InstanceNumber = k + 1
        ds.set_pixel_data((vol[k] + 1024).clip(0, 4095).astype(np.uint16), "MONOCHROME2", 12)
        ds.RescaleSlope, ds.RescaleIntercept = 1, -1024
        ds.WindowCenter, ds.WindowWidth = 40, 400
        ds.ImageOrientationPatient = [1, 0, 0, 0, 1, 0]
        ds.ImagePositionPatient = [-170, -170, k * 5.0]
        ds.PixelSpacing = [1.33, 1.33]
        ds.save_as(folder / f"s{k:03}.dcm", enforce_file_format=True)


def ultrasound(path: Path) -> None:
    """Convex-probe liver clip, 12 frames, with a burned-in header outside the image region."""
    h, w, n = 600, 800, 12
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r = np.hypot(xx - 400, yy + 60)
    th = np.degrees(np.arctan2(xx - 400, yy + 60))
    mask = (np.abs(th) < 36) & (r > 120) & (r < 620) & (yy > 50) & (yy < 570)
    depth = r - 120
    rng = np.random.default_rng(3)
    font = ImageFont.load_default(15)
    frames = []
    for k in range(n):
        e = np.full((h, w), 0.55, np.float32)
        e[depth < 25] = 1.1
        e[(depth >= 25) & (depth < 55)] = 0.35
        gb = ((xx - 330) / 95) ** 2 + ((yy - 300 - 2 * np.sin(k / 3)) / 42) ** 2
        e[(gb > 0.85) & (gb < 1.15)] *= 1.8
        e[(np.abs(xx - 335) < 70) & (yy > 340)] *= 1.35
        e[gb < 1] = 0.02
        noise = rng.rayleigh(1.0, (h, w // 3)).astype(np.float32)
        sp = Image.fromarray((noise * 60).clip(0, 255).astype(np.uint8)).resize((w, h), Image.Resampling.BILINEAR)
        sp_arr = np.asarray(sp.filter(ImageFilter.GaussianBlur(0.8)), np.float32) / 60
        v = np.log1p(6 * (e * sp_arr * (1 - 0.0006 * depth.clip(0, None))).clip(0, None)) / np.log1p(13.2)
        g = (v.clip(0, 1) * 235).astype(np.uint8)
        g[~mask] = 0
        im = Image.fromarray(np.repeat(g[..., None], 3, axis=2))
        d = ImageDraw.Draw(im)
        header = "DEMO HOSPITAL   DEMO PATIENT   ID 0000000   01/01/2026 10:42"
        d.text((14, 12), header, fill=(235, 235, 235), font=font)
        for i, line in enumerate(["C5-1", "4.5 MHz", "Gain 52", "FR 25 Hz"]):
            d.text((10, 90 + 22 * i), line, fill=(200, 200, 200), font=font)
        frames.append(np.asarray(im))
    ds = _dataset(US_MF, "US", generate_uid(), generate_uid())
    ds.set_pixel_data(np.stack(frames), "RGB", 8)
    ds.FrameTime = 40
    region = Dataset()
    region.RegionSpatialFormat, region.RegionDataType, region.RegionFlags = 1, 1, 0
    region.RegionLocationMinX0, region.RegionLocationMinY0 = 110, 50
    region.RegionLocationMaxX1, region.RegionLocationMaxY1 = 690, 570
    region.PhysicalUnitsXDirection = region.PhysicalUnitsYDirection = 3
    region.PhysicalDeltaX = region.PhysicalDeltaY = 0.025
    ds.SequenceOfUltrasoundRegions = Sequence([region])
    ds.save_as(path, enforce_file_format=True)


def _save(widget, name: str) -> None:
    img = widget.grab().toImage()
    path = OUT / name
    img.save(str(path))
    # palette PNGs keep the pictures small in the repository
    Image.open(path).convert("RGB").quantize(colors=128, method=Image.Quantize.MEDIANCUT).save(path, optimize=True)
    print(f"wrote {path.relative_to(OUT.parents[2])} ({path.stat().st_size // 1024} KB)")


def main() -> int:
    from PySide6.QtWidgets import QApplication

    from tomolux.gui.app import ExportDialog, MainWindow
    from tomolux.gui.settings import apply_language

    OUT.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication(sys.argv[:1])
    apply_language("en")
    with tempfile.TemporaryDirectory() as tmp:
        data = Path(tmp)
        ct_phantom(data / "ct")
        ultrasound(data / "us.dcm")

        def pump() -> None:
            for _ in range(20):
                app.processEvents()

        win = MainWindow()
        win.resize(1400, 860)
        win.show()
        win.open_paths([data / "ct", data / "us.dcm"], wait=True)
        win.wait_for_tasks()
        ct = next(i for i, s in enumerate(win.series) if s.modality == "CT")
        us = next(i for i, s in enumerate(win.series) if s.modality == "US")

        win.select_index(ct)
        pump()
        win.set_frame(30, force=True)
        pump()
        _save(win, "player.png")

        win.set_layout("MPR")
        pump()
        _save(win, "mpr.png")
        win.set_layout("single")

        win.select_index(us)
        pump()
        win.set_frame(6, force=True)
        pump()
        _save(win, "ultrasound_masked.png")

        dlg = ExportDialog(win, len(win.series), str(data), anonymize=True)
        dlg.outdir.setText("~/Pictures/tomolux")  # not the temporary folder
        dlg.show()
        pump()
        _save(dlg, "export_dialog.png")
        dlg.close()
        win.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

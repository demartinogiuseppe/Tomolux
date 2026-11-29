"""End-to-end check of a built standalone app (run in CI after PyInstaller).

    python tools/e2e_app.py PATH/TO/tomolux[.exe]

Creates synthetic exams (no real data), converts them with the *built* command line tool
and checks every result: images open, videos decode with the bundled ffmpeg, full-depth
output and volume files (NIfTI, NRRD, Interfile) give back the original values, burned-in
ultrasound text is removed, anonymized
DICOM files carry no patient data, and the terms of use are stated.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import pydicom
from PIL import Image
from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.sequence import Sequence
from pydicom.uid import CTImageStorage, ExplicitVRLittleEndian, generate_uid

US_MF = "1.2.840.10008.5.1.4.1.1.3.1"
NAME = "E2E^SECRET"


def dataset(sop: str, modality: str, series: str) -> Dataset:
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = sop
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds = Dataset()
    ds.file_meta = meta
    ds.SOPClassUID, ds.SOPInstanceUID = sop, meta.MediaStorageSOPInstanceUID
    ds.StudyInstanceUID, ds.SeriesInstanceUID = generate_uid(), series
    ds.Modality, ds.SeriesNumber = modality, 1
    ds.PatientName, ds.PatientID, ds.PatientBirthDate = NAME, "E2E-ID-123", "19500101"
    return ds


def make_inputs(root: Path) -> np.ndarray:
    ct = root / "ct"
    ct.mkdir(parents=True)
    rng = np.random.default_rng(0)
    hu = rng.integers(-1000, 2000, (12, 48, 64)).astype(np.int16)
    series = generate_uid()
    for k in range(hu.shape[0]):
        ds = dataset(CTImageStorage, "CT", series)
        ds.set_pixel_data((hu[k] + 1024).astype(np.uint16), "MONOCHROME2", 12)
        ds.RescaleSlope, ds.RescaleIntercept = 1, -1024
        ds.WindowCenter, ds.WindowWidth = 40, 400
        ds.ImageOrientationPatient = [1, 0, 0, 0, 1, 0]
        ds.ImagePositionPatient = [0, 0, k * 2.0]
        ds.PixelSpacing = [0.7, 0.7]
        ds.save_as(ct / f"{k}.dcm", enforce_file_format=True)

    us = dataset(US_MF, "US", generate_uid())
    frames = np.zeros((8, 60, 80, 3), np.uint8)
    frames[:, 12:52, 10:70] = 120  # image region
    frames[:, 0:8, :] = 250  # burned-in "patient name"
    us.set_pixel_data(frames, "RGB", 8)
    us.FrameTime = 40
    region = Dataset()
    region.RegionSpatialFormat, region.RegionDataType, region.RegionFlags = 1, 1, 0
    region.RegionLocationMinX0, region.RegionLocationMinY0 = 10, 12
    region.RegionLocationMaxX1, region.RegionLocationMaxY1 = 69, 51
    us.SequenceOfUltrasoundRegions = Sequence([region])
    us.save_as(root / "us.dcm", enforce_file_format=True)
    return hu


def run(app: str, *args: str) -> str:
    # the console encoding differs between systems (cp1252 on Windows): checks use ASCII words
    r = subprocess.run([app, *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
    if r.returncode != 0:
        raise SystemExit(f"FAILED: tomolux {' '.join(args)}\n{r.stdout}\n{r.stderr}")
    return r.stdout


def ffmpeg_of(app: str) -> str:
    base = Path(app).resolve().parent
    for cand in [
        *base.glob("_internal/ffmpeg/ffmpeg*"),
        *base.parent.glob("Frameworks/ffmpeg/ffmpeg*"),
        *base.parent.glob("Resources/ffmpeg/ffmpeg*"),
    ]:
        if cand.is_file():
            return str(cand)
    raise SystemExit("bundled ffmpeg not found")


def main(argv: list[str]) -> int:
    app = argv[0]
    ffmpeg = ffmpeg_of(app)
    checks = 0
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        hu = make_inputs(root / "in")
        out = root / "out"

        terms = run(app, "terms")
        assert "not a medical device" in terms and "as is" in terms, terms
        checks += 1

        run(app, "convert", str(root / "in"), "-o", str(out / "auto"))
        run(app, "convert", str(root / "in" / "ct"), "-o", str(out / "full"), "-d", "full", "-f", "png", "-f", "mkv")
        run(app, "convert", str(root / "in" / "ct"), "-o", str(out / "h265"), "-d", "16", "-f", "mp4")
        run(app, "convert", str(root / "in" / "ct"), "-o", str(out / "cor"), "-p", "coronal", "-a", "-f", "png")
        run(app, "convert", str(root / "in"), "-o", str(out / "sheet"), "-f", "pdf", "-f", "sheet")
        run(app, "anonymize", str(root / "in"), "-o", str(out / "anon"))
        vol = root / "vol"  # outside "out": checked on their own below
        run(app, "convert", str(root / "in" / "ct"), "-o", str(vol), "-f", "nii", "-f", "nrrd", "-f", "interfile")

        files = [p for p in out.rglob("*") if p.is_file()]
        for p in files:
            ext = p.suffix.lower()
            if ext in (".png", ".gif", ".jpg"):
                with Image.open(p) as im:
                    im.load()
            elif ext in (".mp4", ".mkv"):
                cmd = [ffmpeg, "-v", "error", "-i", str(p), "-f", "null", "-"]
                r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
                assert r.returncode == 0 and not r.stderr.strip(), f"{p.name}: {r.stderr}"
            elif ext == ".pdf":
                assert p.read_bytes().startswith(b"%PDF"), p.name
            checks += 1
        assert any(p.suffix == ".mp4" for p in (out / "auto").rglob("*")), "no MP4 from the auto conversion"
        assert any(p.suffix == ".mp4" for p in (out / "h265").rglob("*")), "no H.265 MP4"

        # lossless full-depth PNGs give back the original Hounsfield units
        meta = json.loads(next((out / "full").rglob("*.json")).read_text())
        pngs = sorted((out / "full").rglob("*.png"))
        back = np.stack([np.asarray(Image.open(p)) for p in pngs]).astype(float) * meta["slope"] + meta["intercept"]
        assert back.shape == hu.shape and np.array_equal(back, hu), "full-depth output differs from the input"
        checks += 1

        # volume files: original values and slice positions
        import nibabel as nib
        import SimpleITK as sitk

        nii = nib.load(str(next(vol.rglob("*.nii.gz"))))
        assert np.array_equal(np.asarray(nii.dataobj).transpose(2, 1, 0), hu), "NIfTI values differ"
        assert abs(nii.affine[2, 3] - 0.0) < 1e-4 and abs(nii.affine[2, 2] - 2.0) < 1e-4, nii.affine
        assert np.array_equal(sitk.GetArrayFromImage(sitk.ReadImage(str(next(vol.rglob("*.nrrd"))))), hu)
        assert "not for diagnostic use" in next(vol.rglob("*.hv")).read_text()
        for p in vol.rglob("*"):
            if p.is_file() and p.suffix != ".gz":
                assert b"SECRET" not in p.read_bytes(), p.name
        checks += 1

        # ultrasound: the burned-in header is black in every exported frame
        us_pngs = [p for p in (out / "auto").rglob("*.png") if p.name.startswith("US")]
        us_videos = [p for p in (out / "auto").rglob("*.mp4") if p.name.startswith("US")]
        assert us_videos or us_pngs, "no ultrasound output"
        for v in us_videos:
            raw = subprocess.run(
                [ffmpeg, "-v", "error", "-i", str(v), "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                capture_output=True,
                check=True,
            ).stdout
            assert raw, "empty video"
            w = h = None
            probe = subprocess.run(
                [ffmpeg, "-i", str(v)], capture_output=True, text=True, encoding="utf-8", errors="replace"
            ).stderr
            for token in probe.replace(",", " ").split():
                if "x" in token and token.split("x")[0].isdigit() and token.split("x")[1].isdigit():
                    w, h = (int(x) for x in token.split("x"))
                    break
            assert w and h, "video size unknown"
            frames = np.frombuffer(raw, np.uint8)[: (len(raw) // (w * h)) * w * h].reshape(-1, h, w)
            top = frames[:, : max(1, h * 5 // 60), :]
            assert top.max() < 40, f"burned-in text visible in {v.name} (max {top.max()})"
        checks += 1

        # anonymized DICOM: no name, ID or birth date left; ultrasound pixels masked
        for p in (out / "anon").rglob("*.dcm"):
            ds = pydicom.dcmread(p)
            text = str(ds)
            assert "SECRET" not in text and "E2E-ID-123" not in text and "19500101" not in text, p.name
            if ds.Modality == "US":
                assert ds.pixel_array[:, 0:8].max() == 0, "burned-in text left in anonymized ultrasound"
                assert ds.BurnedInAnnotation == "NO"
            checks += 1
    print(f"e2e: {checks} checks passed with {app}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

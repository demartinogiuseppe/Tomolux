"""Synthetic DICOM builders for tests (no real patient data anywhere)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np
import pydicom
import pytest
from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.encaps import encapsulate
from pydicom.uid import (
    CTImageStorage,
    ExplicitVRLittleEndian,
    MPEG4HP41,
    UltrasoundMultiFrameImageStorage,
    VideoEndoscopicImageStorage,
    generate_uid,
)

from medconv.video import ffmpeg_exe

PATIENT_NAME = "Rossi^Mario"
PATIENT_ID = "PID-123456"


def base_dataset(sop_class, modality: str, series_uid: str | None = None, ts=ExplicitVRLittleEndian) -> Dataset:
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = sop_class
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = ts
    ds = Dataset()
    ds.file_meta = meta
    ds.SOPClassUID = sop_class
    ds.SOPInstanceUID = meta.MediaStorageSOPInstanceUID
    ds.StudyInstanceUID = generate_uid()
    ds.SeriesInstanceUID = series_uid or generate_uid()
    ds.Modality = modality
    ds.SeriesNumber = 3
    ds.PatientName = PATIENT_NAME
    ds.PatientID = PATIENT_ID
    ds.PatientBirthDate = "19600101"
    ds.StudyDate = "20250101"
    ds.InstitutionName = "Ospedale Test"
    return ds


@pytest.fixture
def ct_series(tmp_path) -> tuple[Path, np.ndarray]:
    """5 CT slices written in shuffled order; slice k has HU value k*100."""
    folder = tmp_path / "ct"
    folder.mkdir()
    series_uid = generate_uid()
    order = [3, 0, 4, 1, 2]
    for n, k in enumerate(order):
        ds = base_dataset(CTImageStorage, "CT", series_uid)
        hu = np.full((32, 48), k * 100, np.int16)
        hu[0, 0] = -1000
        raw = (hu + 1024).astype(np.uint16)
        ds.set_pixel_data(raw, "MONOCHROME2", 12)
        ds.RescaleSlope, ds.RescaleIntercept = 1, -1024
        ds.WindowCenter, ds.WindowWidth = 40, 400
        ds.ImageOrientationPatient = [1, 0, 0, 0, 1, 0]
        ds.ImagePositionPatient = [0, 0, float(k) * 2.5]
        ds.PixelSpacing = [0.5, 0.5]
        ds.InstanceNumber = 10 - k  # deliberately disagrees with position
        ds.save_as(folder / f"file{n}.dcm", enforce_file_format=True)
    return folder, np.arange(5) * 100


@pytest.fixture
def us_cine(tmp_path) -> Path:
    """Grayscale ultrasound cine: 12 frames, 20 fps via FrameTime=50 ms."""
    ds = base_dataset(UltrasoundMultiFrameImageStorage, "US")
    frames = np.stack([np.full((40, 60), i * 20, np.uint8) for i in range(12)])
    ds.set_pixel_data(frames, "MONOCHROME2", 8)
    ds.FrameTime = 50
    ds.PixelSpacing = [0.2, 0.1]  # non-square: height/width = 2
    path = tmp_path / "us.dcm"
    ds.save_as(path, enforce_file_format=True)
    return path


@pytest.fixture
def mono1(tmp_path) -> Path:
    ds = base_dataset("1.2.840.10008.5.1.4.1.1.1", "CR")
    arr = np.zeros((16, 16), np.uint16)
    arr[:, 8:] = 4095
    ds.set_pixel_data(arr, "MONOCHROME1", 12)
    path = tmp_path / "cr.dcm"
    ds.save_as(path, enforce_file_format=True)
    return path


@pytest.fixture
def h264_dicom(tmp_path) -> Path:
    """Video Endoscopic image with an encapsulated H.264 bitstream (25 frames)."""
    raw = tmp_path / "clip.h264"
    subprocess.run(
        [ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "lavfi", "-i",
         "testsrc=size=160x120:rate=25:duration=1", "-c:v", "libx264",
         "-pix_fmt", "yuv420p", "-profile:v", "high", "-f", "h264", str(raw)],
        check=True,
    )
    ds = base_dataset(VideoEndoscopicImageStorage, "ES", ts=MPEG4HP41)
    ds.Rows, ds.Columns = 120, 160
    ds.SamplesPerPixel = 3
    ds.PhotometricInterpretation = "YBR_PARTIAL_420"
    ds.BitsAllocated = ds.BitsStored = 8
    ds.HighBit = 7
    ds.PixelRepresentation = 0
    ds.PlanarConfiguration = 0
    ds.NumberOfFrames = 25
    ds.FrameTime = 40
    ds.PixelData = encapsulate([raw.read_bytes()])
    ds["PixelData"].VR = "OB"
    path = tmp_path / "video.dcm"
    ds.save_as(path, enforce_file_format=True)
    return path


@pytest.fixture
def pydicom_samples() -> Path:
    import pydicom.data

    return Path(pydicom.data.__file__).parent / "test_files"

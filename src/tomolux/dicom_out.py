"""Write exported frames back as DICOM Secondary Capture objects.

- one 8-bit grayscale or colour image: Secondary Capture Image Storage
- several frames: Multi-frame Grayscale Byte / Grayscale Word / True Color SC
- lossless full-range exports keep RescaleSlope/Intercept, so original values (e.g. HU)
  survive; cine loops keep their frame time
- anonymous by default (new UIDs, 'ANONYMOUS' patient). Without anonymization, patient
  and study attributes are copied from the source DICOM, so the derived series attaches
  to the same study in a PACS.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import numpy as np
import pydicom
from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.uid import UID, ExplicitVRLittleEndian, RLELossless, generate_uid

from . import __version__
from .model import Series

SC = "1.2.840.10008.5.1.4.1.1.7"
MF_GRAY_BYTE = "1.2.840.10008.5.1.4.1.1.7.2"
MF_GRAY_WORD = "1.2.840.10008.5.1.4.1.1.7.3"
MF_TRUE_COLOR = "1.2.840.10008.5.1.4.1.1.7.4"

# copied from the source when the export is not anonymized
IDENTITY_KEYWORDS = (
    "PatientName",
    "PatientID",
    "IssuerOfPatientID",
    "PatientBirthDate",
    "PatientSex",
    "PatientAge",
    "StudyInstanceUID",
    "StudyDate",
    "StudyTime",
    "StudyID",
    "AccessionNumber",
    "StudyDescription",
    "ReferringPhysicianName",
)


def sop_class_for(frames: np.ndarray) -> str:
    color = frames.ndim == 4
    if frames.shape[0] == 1 and frames.dtype == np.uint8:
        return SC
    if color:
        return MF_TRUE_COLOR
    return MF_GRAY_WORD if frames.dtype == np.uint16 else MF_GRAY_BYTE


def _source_header(series: Series) -> Dataset | None:
    for f in series.source_files[:1]:
        try:
            return pydicom.dcmread(f, stop_before_pixels=True)
        except Exception:  # noqa: BLE001 - not DICOM (NIfTI, video, ...)
            return None
    return None


def write_secondary_capture(
    frames: np.ndarray,
    path: Path,
    series: Series,
    *,
    anonymize: bool = True,
    rescale: tuple[float, float] | None = None,
    units: str | None = None,
    fps: float | None = None,
    pixel_spacing_mm: tuple[float, float] | None = None,
    description: str = "",
    burned_in: bool = False,
    compress: bool = True,
) -> Path:
    """Write ``frames`` ((N,H,W) uint8/uint16 or (N,H,W,3) uint8) as one DICOM file."""
    if frames.ndim == 3 and frames.shape[-1] == 3 and frames.dtype == np.uint8 and series.is_color:
        frames = frames[np.newaxis]  # a single colour image
    if frames.ndim not in (3, 4):
        raise ValueError(f"unexpected frame array shape {frames.shape}")
    sop_class = sop_class_for(frames)
    now = dt.datetime.now()

    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = UID(sop_class)
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    meta.ImplementationVersionName = f"TOMOLUX_{__version__}"[:16]
    ds = Dataset()
    ds.file_meta = meta
    ds.SpecificCharacterSet = "ISO_IR 192"
    ds.SOPClassUID = UID(sop_class)
    ds.SOPInstanceUID = meta.MediaStorageSOPInstanceUID

    source = None if anonymize else _source_header(series)
    if source is not None:
        for kw in IDENTITY_KEYWORDS:
            if kw in source:
                elem = source.data_element(kw)
                if elem is not None:
                    setattr(ds, kw, elem.value)
    else:
        ds.PatientName = "ANONYMOUS"
        ds.PatientID = "ANONYMOUS"
        ds.PatientIdentityRemoved = "YES"
        ds.DeidentificationMethod = "Tomolux export"
        ds.StudyInstanceUID = generate_uid()
    for kw in (
        "PatientName",
        "PatientID",
        "PatientBirthDate",
        "PatientSex",
        "StudyDate",
        "StudyTime",
        "StudyID",
        "AccessionNumber",
        "ReferringPhysicianName",
    ):  # type 2: present, may be empty
        if kw not in ds:
            setattr(ds, kw, "")
    ds.SeriesInstanceUID = generate_uid()
    ds.SeriesNumber = 9000
    ds.InstanceNumber = 1
    ds.Modality = series.modality or "OT"
    ds.ConversionType = "WSD"  # workstation
    ds.SeriesDescription = ("Tomolux: " + description)[:64]
    ds.ImageType = ["DERIVED", "SECONDARY"]
    ds.DerivationDescription = (f"Tomolux {__version__}: {description}")[:1024]
    ds.BurnedInAnnotation = "YES" if burned_in else "NO"
    ds.ContentDate = now.strftime("%Y%m%d")
    ds.ContentTime = now.strftime("%H%M%S")
    ds.SecondaryCaptureDeviceManufacturer = "Tomolux"
    ds.SecondaryCaptureDeviceSoftwareVersions = __version__

    color = frames.ndim == 4
    bits = 16 if frames.dtype == np.uint16 else 8
    pixels = frames[0] if sop_class == SC else frames
    ds.set_pixel_data(pixels, "RGB" if color else "MONOCHROME2", bits, generate_instance_uid=False)
    if sop_class != SC:
        ds.NumberOfFrames = frames.shape[0]
        if fps and fps > 0 and frames.shape[0] > 1:
            ds.FrameTime = f"{1000.0 / fps:.3f}"
            ds.CineRate = int(round(fps))
            ds.FrameIncrementPointer = pydicom.tag.Tag("FrameTime")
        else:  # a stack of slices: frames advance in space, not in time
            step = series.spacing[0] if series.spacing else 1.0
            ds.SliceLocationVector = [f"{i * step:.6g}" for i in range(frames.shape[0])]
            ds.FrameIncrementPointer = pydicom.tag.Tag("SliceLocationVector")
    if rescale is not None and not color:
        slope, intercept = rescale
        ds.RescaleSlope = f"{slope:.10g}"[:16]
        ds.RescaleIntercept = f"{intercept:.10g}"[:16]
        ds.RescaleType = (units or "US")[:16]
    if pixel_spacing_mm:
        ds.PixelSpacing = [f"{pixel_spacing_mm[0]:.6g}", f"{pixel_spacing_mm[1]:.6g}"]  # row, column
        ds.PixelSpacingCalibrationType = "GEOMETRY"
    if compress:
        ds.compress(RLELossless, generate_instance_uid=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    ds.save_as(path, enforce_file_format=True)
    return path

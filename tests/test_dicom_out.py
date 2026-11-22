"""Export as DICOM Secondary Capture."""

from __future__ import annotations

import numpy as np
import pydicom
import pytest
from pydicom.uid import RLELossless

from medconv.cli import main
from medconv.dicom_out import MF_GRAY_BYTE, MF_GRAY_WORD, MF_TRUE_COLOR, SC
from medconv.export import ViewOptions, export_series, plan_export
from medconv.loader import load

from .conftest import PATIENT_ID, PATIENT_NAME


def _one(paths):
    return next(p for p in paths if p.suffix == ".dcm")


def test_volume_8bit_is_anonymous_multiframe_sc(ct_series, tmp_path):
    folder, _ = ct_series
    s = load([folder])[0][0]
    path = _one(export_series(s, tmp_path / "out", ["dcm"]))
    ds = pydicom.dcmread(path)
    assert ds.SOPClassUID == MF_GRAY_BYTE and int(ds.NumberOfFrames) == 5
    assert ds.file_meta.TransferSyntaxUID == RLELossless
    assert str(ds.PatientName) == "ANONYMOUS" and ds.PatientID == "ANONYMOUS"
    assert ds.ImageType == ["DERIVED", "SECONDARY"] and ds.BurnedInAnnotation == "NO"
    assert ds.FrameIncrementPointer == pydicom.tag.Tag("SliceLocationVector")
    assert [float(v) for v in ds.SliceLocationVector] == [0, 2.5, 5, 7.5, 10]
    assert [float(v) for v in ds.PixelSpacing] == [0.5, 0.5]
    raw = path.read_bytes()
    assert PATIENT_NAME.encode() not in raw and PATIENT_ID.encode() not in raw


def test_full_depth_keeps_hounsfield_units(ct_series, tmp_path):
    folder, _ = ct_series
    s = load([folder])[0][0]
    path = _one(export_series(s, tmp_path, ["dcm"], depth="full"))
    ds = pydicom.dcmread(path)
    assert ds.SOPClassUID == MF_GRAY_WORD and ds.RescaleType == "HU"
    back = load([path])[0][0]  # medconv reads its own output
    assert np.array_equal(np.asarray(back.frames), np.asarray(s.frames))


def test_identity_copied_without_anonymization(ct_series, tmp_path):
    folder, _ = ct_series
    s = load([folder])[0][0]
    src = pydicom.dcmread(s.source_files[0])  # the file the series takes its identity from
    ds = pydicom.dcmread(_one(export_series(s, tmp_path, ["dcm"], anonymize=False)))
    assert str(ds.PatientName) == PATIENT_NAME and ds.PatientID == PATIENT_ID
    assert ds.StudyInstanceUID == src.StudyInstanceUID  # attaches to the same study
    assert ds.SeriesInstanceUID != src.SeriesInstanceUID  # but is a new series


def test_single_image_and_colour(mono1, us_with_text, tmp_path):
    single = pydicom.dcmread(_one(export_series(load([mono1])[0][0], tmp_path / "a", ["dcm"])))
    assert single.SOPClassUID == SC and "NumberOfFrames" not in single
    us = load([us_with_text])[0][0]
    cine = pydicom.dcmread(_one(export_series(us, tmp_path / "b", ["dcm"])))
    assert cine.SOPClassUID == MF_TRUE_COLOR and int(cine.NumberOfFrames) == 6
    assert float(cine.FrameTime) == pytest.approx(40.0) and cine.FrameIncrementPointer == pydicom.tag.Tag("FrameTime")
    assert cine.pixel_array[:, 0:8].max() == 0  # burned-in text masked before writing
    assert cine.BurnedInAnnotation == "NO"


def test_unmasked_risk_is_flagged(us_cine, tmp_path):
    ds = pydicom.dcmread(_one(export_series(load([us_cine])[0][0], tmp_path, ["dcm"])))
    assert ds.BurnedInAnnotation == "YES"  # ultrasound without regions: text may remain


def test_colormap_and_projection_to_dicom(ct_series, tmp_path):
    from medconv.render import Slab

    folder, _ = ct_series
    s = load([folder])[0][0]
    path = _one(export_series(s, tmp_path, ["dcm"], view=ViewOptions("hot", Slab("mip", None))))
    ds = pydicom.dcmread(path)
    assert ds.SOPClassUID == SC and ds.PhotometricInterpretation == "RGB"
    assert "mip all" in ds.DerivationDescription and "colormap hot" in ds.DerivationDescription


def test_float_cannot_go_to_dicom(ct_series):
    folder, _ = ct_series
    with pytest.raises(ValueError, match="TIFF"):
        plan_export(load([folder])[0][0], ["dcm"], depth="float")


def test_cli_dcm(ct_series, tmp_path):
    folder, _ = ct_series
    out = tmp_path / "o"
    assert main(["convert", str(folder), "-o", str(out), "-f", "dcm", "-d", "16"]) == 0
    assert pydicom.dcmread(next(out.glob("*.dcm"))).SOPClassUID == MF_GRAY_WORD

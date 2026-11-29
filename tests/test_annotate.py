"""Scale bar, orientation letters and contact sheets."""

from __future__ import annotations

import nibabel as nib
import numpy as np
import pydicom
import pytest
from PIL import Image

from tomolux.annotate import annotate, direction_letters, nice_length, orientation_labels
from tomolux.cli import main
from tomolux.export import export_series, plan_export
from tomolux.loader import load
from tomolux.reformat import reformat
from tomolux.sheets import sheet_indices

from .conftest import PATIENT_NAME


def test_direction_letters():
    assert direction_letters([1, 0, 0]) == "L"
    assert direction_letters([-1, 0, 0]) == "R"
    assert direction_letters([0, 1, 0]) == "P"
    assert direction_letters([0, 0, 1]) == "S"
    assert direction_letters([0.8, -0.6, 0]) == "LA"  # oblique
    assert direction_letters([0.99, 0.1, 0]) == "L"  # small components ignored


def test_axial_and_reformat_labels(ct_series):
    folder, _ = ct_series
    s = load([folder])[0][0]
    assert orientation_labels(s) == {"right": "L", "left": "R", "bottom": "P", "top": "A"}
    assert orientation_labels(reformat(s, "coronal")) == {"right": "L", "left": "R", "bottom": "I", "top": "S"}
    assert orientation_labels(reformat(s, "sagittal")) == {"right": "P", "left": "A", "bottom": "I", "top": "S"}


def test_nifti_and_projection_labels(tmp_path, mono1):
    nib.save(nib.Nifti1Image(np.zeros((8, 8, 4), np.float32), np.eye(4)), tmp_path / "v.nii")
    assert orientation_labels(load([tmp_path / "v.nii"])[0][0])["right"] == "L"
    ds = pydicom.dcmread(mono1)
    ds.PatientOrientation = ["A", "F"]  # chest X-ray style, no ImageOrientationPatient
    ds.save_as(tmp_path / "cr_oriented.dcm")
    assert orientation_labels(load([tmp_path / "cr_oriented.dcm"])[0][0]) == {
        "right": "A",
        "left": "P",
        "bottom": "F",
        "top": "H",
    }
    assert orientation_labels(load([mono1])[0][0]) is None


def test_nice_length():
    assert nice_length(37) == 20 and nice_length(9.9) == 5 and nice_length(100) == 100 and nice_length(0.3) == 0.2


def test_annotate_draws_bar_and_letters():
    img = Image.new("L", (200, 160), 0)
    out = np.asarray(annotate(img, 0.5, {"right": "L", "left": "R", "top": "A", "bottom": "P"}))
    assert out[120:, 100:].max() == 255  # scale bar bottom right
    assert out[60:100, :20].max() > 200 and out[60:100, -20:].max() > 200  # side letters (anti-aliased)
    assert out[70:90, 80:120].max() == 0  # centre untouched
    assert np.asarray(img).max() == 0  # input unchanged


def test_ultrasound_calibration_gives_spacing(tmp_path, us_with_text):
    ds = pydicom.dcmread(us_with_text)
    region = ds.SequenceOfUltrasoundRegions[0]
    region.PhysicalUnitsXDirection = region.PhysicalUnitsYDirection = 3  # cm
    region.PhysicalDeltaX = region.PhysicalDeltaY = 0.02  # 0.2 mm per pixel
    ds.save_as(tmp_path / "cal.dcm")
    s = load([tmp_path / "cal.dcm"])[0][0]
    assert s.spacing is not None and s.spacing[1:] == pytest.approx((0.2, 0.2))


def test_export_with_annotations(ct_series, tmp_path):
    folder, _ = ct_series
    s = load([folder])[0][0]
    plain = np.asarray(Image.open(export_series(s, tmp_path / "a", ["png"])[2]))
    ann = np.asarray(Image.open(export_series(s, tmp_path / "b", ["png"], annotations=True)[2]))
    assert plain.shape == ann.shape and (plain != ann).sum() > 20
    notes: list[str] = []
    export_series(s, tmp_path / "c", ["png"], depth="full", annotations=True, notes=notes)
    assert any("8-bit" in n for n in notes)


def test_sheet_indices():
    assert sheet_indices(100, 5) == [0, 25, 50, 74, 99]
    assert sheet_indices(3, 30) == [0, 1, 2]
    assert sheet_indices(0, 5) == []


def test_contact_sheet_png_and_pdf(us_cine, tmp_path):
    s = load([us_cine])[0][0]
    paths = export_series(s, tmp_path, ["sheet", "pdf"], sheet_tiles=24)
    png = next(p for p in paths if p.suffix == ".png")
    pdf = next(p for p in paths if p.suffix == ".pdf")
    sheet = Image.open(png)
    assert sheet.width > 3 * 256 and sheet.height > 2 * 256
    data = pdf.read_bytes()
    assert data.startswith(b"%PDF") and data.count(b"/Type /Page\n") + data.count(b"/Type /Page ") >= 1
    assert PATIENT_NAME.encode() not in data and b"Rossi" not in data
    assert png.name.endswith("_sheet.png") and pdf.name.endswith("_sheet.pdf")


def test_sheet_is_8_bit_only(ct_series):
    folder, _ = ct_series
    plan = plan_export(load([folder])[0][0], ["sheet"], depth="16")
    assert plan.formats == ["sheet"] and plan.depth == "8" and any("8 bits" in n for n in plan.notes)


def test_cli_sheet_and_annotate(ct_series, tmp_path):
    folder, _ = ct_series
    out = tmp_path / "o"
    assert main(["convert", str(folder), "-o", str(out), "-f", "sheet", "-f", "png", "--annotate"]) == 0
    assert len(list(out.glob("*_sheet.png"))) == 1 and len(list(out.rglob("*_0001.png"))) == 1


def test_masks_apply_to_sheets(us_with_text, tmp_path):
    s = load([us_with_text])[0][0]
    on = export_series(s, tmp_path / "on", ["sheet"])[0]
    off = export_series(s, tmp_path / "off", ["sheet"], anonymize=False)[0]
    assert (np.asarray(Image.open(on)) != np.asarray(Image.open(off))).any()

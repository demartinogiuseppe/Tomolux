"""Anonymization options (dates, pseudonyms, free text), audit log and defacing."""

from __future__ import annotations

import csv
import datetime as dt
import os

import numpy as np
import pydicom
import pytest
from pydicom.uid import CTImageStorage, generate_uid

from medconv.anonymize import (
    AnonymizeOptions,
    anonymize_dataset,
    anonymize_files,
    date_offset_days,
    patient_pseudonym,
)
from medconv.cli import main
from medconv.deface import DefaceError, deface_mask
from medconv.loader import load
from medconv.model import Series

from .conftest import PATIENT_ID, PATIENT_NAME, base_dataset


def _ds(patient="Rossi^Mario", pid="P1", study_date="20250310"):
    ds = base_dataset(CTImageStorage, "CT")
    ds.PatientName, ds.PatientID = patient, pid
    ds.StudyDate, ds.SeriesDate, ds.StudyTime = study_date, study_date, "101500"
    ds.AcquisitionDateTime = study_date + "101530.5"
    ds.StudyDescription = "CT head for Mario Rossi"
    ds.SeriesDescription = "axial 5mm"
    ds.PatientAge, ds.PatientSex, ds.PatientWeight = "064Y", "M", "82"
    return ds


def test_defaults_remove_dates_descriptions_characteristics():
    ds = anonymize_dataset(_ds(), salt="s")
    assert ds.StudyDate == "" and ds.StudyTime == "" and ds.AcquisitionDateTime == ""
    for kw in ("StudyDescription", "SeriesDescription", "PatientAge", "PatientSex", "PatientWeight"):
        assert kw not in ds, kw
    assert str(ds.PatientName).startswith("ANON-") and ds.PatientName == ds.PatientID
    assert ds.LongitudinalTemporalInformationModified == "REMOVED"


def test_pseudonyms_stable_per_patient_and_salt():
    a1 = anonymize_dataset(_ds(pid="P1"), salt="s").PatientID
    a2 = anonymize_dataset(_ds(pid="P1"), salt="s").PatientID
    b = anonymize_dataset(_ds(pid="P2", patient="Bianchi^Anna"), salt="s").PatientID
    other_salt = anonymize_dataset(_ds(pid="P1"), salt="t").PatientID
    assert a1 == a2 != b and a1 != other_salt
    assert patient_pseudonym("x", "s") == patient_pseudonym("x", "s")
    shared = anonymize_dataset(_ds(), salt="s", options=AnonymizeOptions(pseudonym=False))
    assert shared.PatientID == "ANONYMOUS"


def test_date_shift_keeps_intervals():
    opts = AnonymizeOptions(dates="shift")
    first = anonymize_dataset(_ds(study_date="20250310"), salt="s", options=opts)
    later = anonymize_dataset(_ds(study_date="20250402"), salt="s", options=opts)
    d1 = dt.datetime.strptime(first.StudyDate, "%Y%m%d")
    d2 = dt.datetime.strptime(later.StudyDate, "%Y%m%d")
    assert (d2 - d1).days == 23  # interval between the two exams preserved
    shift = date_offset_days("P1|Rossi^Mario", "s")  # offset keyed on patient ID and name
    assert d1.date() == dt.date(2025, 3, 10) - dt.timedelta(days=shift)
    assert 365 <= shift <= 3650
    assert first.AcquisitionDateTime.startswith(first.StudyDate) and first.AcquisitionDateTime.endswith("101530.5")
    assert first.StudyTime == "101500" and first.LongitudinalTemporalInformationModified == "MODIFIED"
    other = anonymize_dataset(_ds(pid="P9", patient="Verdi^Luca"), salt="s", options=opts)
    assert other.StudyDate != first.StudyDate  # each patient gets its own secret shift


def test_keep_options():
    opts = AnonymizeOptions(dates="keep", keep_descriptions=True, keep_characteristics=True)
    ds = anonymize_dataset(_ds(), salt="s", options=opts)
    assert ds.StudyDate == "20250310" and ds.SeriesDescription == "axial 5mm" and ds.PatientAge == "064Y"


def test_batch_and_log(ct_series, us_cine, tmp_path):
    folder, _ = ct_series
    files = sorted(folder.glob("*.dcm")) + [us_cine]
    out = tmp_path / "anon"
    results = anonymize_files(files, out, "secret", AnonymizeOptions(dates="shift"))
    assert len(results) == 6 and all(r.status != "error" for r in results)
    assert {r.status for r in results} == {"clean", "unmasked"}
    log = (out / "anonymization_log.csv").read_text()
    for secret in (PATIENT_NAME, PATIENT_ID, str(folder), folder.name, "Ospedale"):
        assert secret not in log, secret
    rows = [r for r in csv.reader(line for line in log.splitlines() if not line.startswith("#"))]
    assert rows[0][:3] == ["output", "modality", "sop_class"] and len(rows) == 7
    assert "dates shift" in log


def _head_phantom(folder, n=40, h=80, w=72, axial=True):
    """CT head with a nose and chin in front, a 'brain' inside; slices inferior -> superior."""
    folder.mkdir(parents=True, exist_ok=True)
    z, y, x = np.mgrid[0:n, 0:h, 0:w].astype(np.float32)
    vol = np.full((n, h, w), -1000, np.float32)
    head = ((z - n / 2) / (n / 2 - 1)) ** 2 + ((y - h * 0.52) / (h * 0.42)) ** 2 + ((x - w / 2) / (w * 0.4)) ** 2 <= 1
    vol[head] = 40
    brain = ((z - n * 0.62) / (n * 0.26)) ** 2 + ((y - h * 0.56) / (h * 0.3)) ** 2 + (
        (x - w / 2) / (w * 0.29)
    ) ** 2 <= 1
    vol[brain] = 30
    nose = (y >= h * 0.06) & (y <= h * 0.14) & (z >= n * 0.23) & (z <= n * 0.4) & (abs(x - w / 2) <= 4)
    vol[nose] = 40
    series_uid, study_uid = generate_uid(), generate_uid()
    for k in range(n):
        ds = base_dataset(CTImageStorage, "CT", series_uid)
        ds.StudyInstanceUID = study_uid
        ds.set_pixel_data((vol[k] + 1024).astype(np.uint16), "MONOCHROME2", 12)
        ds.RescaleSlope, ds.RescaleIntercept = 1, -1024
        ds.ImageOrientationPatient = [1, 0, 0, 0, 1, 0] if axial else [1, 0, 0, 0, 0, -1]
        ds.ImagePositionPatient = [0, 0, float(k) * 2] if axial else [0, float(k) * 2, 0]
        ds.PixelSpacing = [1, 1]
        ds.InstanceNumber = k + 1
        ds.save_as(folder / f"{k:03d}.dcm", enforce_file_format=True)
    return folder, nose, brain


def test_deface_phantom(tmp_path):
    folder, nose, brain = _head_phantom(tmp_path / "head")
    s = load([folder])[0][0]
    m = deface_mask(s)
    assert m[nose].mean() == 1.0 and m[brain].mean() == 0.0


def test_deface_refuses_unsuitable_volumes(tmp_path, ct_series):
    folder, _ = ct_series
    with pytest.raises(DefaceError):
        deface_mask(load([folder])[0][0])  # 5 slices only
    cor, _, _ = _head_phantom(tmp_path / "cor", axial=False)
    with pytest.raises(DefaceError, match="axial"):
        deface_mask(load([cor])[0][0])
    s = Series(label="x", modality="CT", kind="volume", frames=np.zeros((20, 8, 8), np.float32), info={})
    with pytest.raises(DefaceError, match="orientation"):
        deface_mask(s)


def test_anonymize_with_deface(tmp_path):
    folder, nose, brain = _head_phantom(tmp_path / "head")
    out = tmp_path / "anon"
    results = anonymize_files(sorted(folder.glob("*.dcm")), out, "s", deface_volumes=True)
    assert all(r.defaced for r in results)
    back = load([out])[0][0]
    vol = np.asarray(back.frames)
    assert vol[nose].max() <= -1000 + 1 and np.all(vol[brain] == 30)
    assert "defaced" in pydicom.dcmread(next(out.glob("*.dcm"))).DeidentificationMethod


def test_cli_deface_also_covers_reformats(tmp_path):
    folder, nose, _ = _head_phantom(tmp_path / "head")
    out = tmp_path / "o"
    assert (
        main(
            [
                "convert",
                str(folder),
                "-o",
                str(out),
                "-f",
                "png",
                "-p",
                "acquired",
                "-p",
                "sagittal",
                "--deface",
                "-d",
                "full",
            ]
        )
        == 0
    )
    sag = sorted(out.glob("*_sag/*.png"))
    assert sag and all("defaced" in p.parent.name for p in sag)
    assert main(["anonymize", str(folder), "-o", str(tmp_path / "a"), "--deface", "--dates", "shift"]) == 0
    assert (tmp_path / "a" / "anonymization_log.csv").exists()


def test_player_anonymize_dialog(tmp_path, us_cine, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    monkeypatch.setenv("MEDCONV_SETTINGS", str(tmp_path / "s.ini"))
    from PySide6.QtWidgets import QApplication

    from medconv.gui import app as gui_app
    from medconv.gui.anonymize_dialog import AnonymizeDialog

    monkeypatch.setattr(gui_app, "_message", lambda *a: None)
    app = QApplication.instance() or QApplication([])
    win = gui_app.MainWindow()
    win.show()
    win.open_paths([us_cine], wait=True)
    win.current.hide_regions.append((0, 0, 59, 9))
    dlg = AnonymizeDialog(win, str(tmp_path / "out"), 1)
    assert dlg.pseudonym.isChecked() and dlg.pixels.isChecked() and dlg.options().dates == "remove"
    win.run_anonymize([win.current], dlg.output(), dlg.secret(), dlg.options(), True, False, wait=True)
    win.wait_for_tasks()
    out = pydicom.dcmread(next((tmp_path / "out").glob("*.dcm")))
    assert out.pixel_array[:, 0:10].max() == 0  # the series' manual mask was applied
    assert str(out.PatientName).startswith("ANON-")
    win.close()
    app.processEvents()

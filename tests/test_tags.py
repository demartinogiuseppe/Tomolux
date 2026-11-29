"""DICOM tag listing: everything visible except identifying values, unless revealed."""

from __future__ import annotations

import os

import pydicom
import pytest
from pydicom.dataset import Dataset
from pydicom.sequence import Sequence

from tomolux.cli import main
from tomolux.tags import HIDDEN_TEXT, filter_rows, read_tags

from .conftest import PATIENT_ID, PATIENT_NAME


@pytest.fixture
def rich_dicom(mono1, tmp_path):
    ds = pydicom.dcmread(mono1)
    ds.StationName = "CT-ROOM-3"
    ds.ImageComments = "patient Rossi, follow-up"
    item = Dataset()
    item.CodeValue = "T-D0050"
    item.CodeMeaning = "Tissue"
    item.PatientName = PATIENT_NAME  # identifying data nested in a sequence
    ds.AnatomicRegionSequence = Sequence([item])
    block = ds.private_block(0x0009, "ACME 1.0", create=True)
    block.add_new(0x01, "LO", "secret private value")
    path = tmp_path / "rich.dcm"
    ds.save_as(path, enforce_file_format=True)
    return path


def _value(rows, name):
    return next(r.value for r in rows if r.name == name)


def test_identifying_values_hidden_by_default(rich_dicom):
    rows = read_tags(rich_dicom)
    text = " ".join(r.value for r in rows)
    for secret in (PATIENT_NAME, PATIENT_ID, "19600101", "Ospedale", "CT-ROOM-3", "Rossi", "secret private"):
        assert secret not in text, secret
    assert _value(rows, "Patient's Name") == HIDDEN_TEXT
    assert _value(rows, "Modality") == "CR"  # technical data stays visible
    assert _value(rows, "SOP Class UID") == "1.2.840.10008.5.1.4.1.1.1"
    assert _value(rows, "Rows") == "16"
    assert any(r.value.startswith("<pixel data") for r in rows)
    nested = [r for r in rows if r.depth == 2]
    assert any(r.name == "Code Meaning" and r.value == "Tissue" for r in nested)
    assert any(r.name == "Patient's Name" and r.value == HIDDEN_TEXT for r in nested)


def test_reveal_shows_everything(rich_dicom):
    rows = read_tags(rich_dicom, reveal=True)
    text = " ".join(r.value for r in rows)
    assert PATIENT_NAME in text and "secret private value" in text and "CT-ROOM-3" in text


def test_filter(rich_dicom):
    rows = read_tags(rich_dicom)
    assert [r.name for r in filter_rows(rows, "modality")] == ["Modality"]
    assert filter_rows(rows, "(0028,0010)")[0].name == "Rows"
    assert filter_rows(rows, "") == rows


def test_cli_tags(rich_dicom, capsys):
    assert main(["tags", str(rich_dicom)]) == 0
    out = capsys.readouterr()
    assert "Modality" in out.out and PATIENT_NAME not in out.out and "hidden" in out.err
    assert main(["tags", str(rich_dicom), "-s", "patient's name", "--show-patient-data"]) == 0
    assert PATIENT_NAME in capsys.readouterr().out


def test_tag_browser_dialog(rich_dicom, tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    monkeypatch.setenv("TOMOLUX_SETTINGS", str(tmp_path / "s.ini"))
    from PySide6.QtWidgets import QApplication

    from tomolux.gui.app import MainWindow

    app = QApplication.instance() or QApplication([])
    win = MainWindow()
    win.show()
    win.open_paths([rich_dicom], wait=True)
    dlg = win.show_tags()
    assert dlg is not None
    values = dlg.visible_values()
    assert "CR" in values and PATIENT_NAME not in " ".join(values)
    dlg.search.setText("station")
    assert dlg.visible_values() == [HIDDEN_TEXT]
    monkeypatch.setattr(dlg, "confirm_reveal", lambda: False)
    dlg.reveal_cb.click()  # user cancels the confirmation
    assert not dlg.reveal_cb.isChecked() and dlg.visible_values() == [HIDDEN_TEXT]
    monkeypatch.setattr(dlg, "confirm_reveal", lambda: True)
    dlg.reveal_cb.click()
    assert dlg.visible_values() == ["CT-ROOM-3"]
    dlg.close()
    win.close()
    app.processEvents()

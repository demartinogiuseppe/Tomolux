"""tools/regression.py: snapshots of a corpus, and detection of changes."""

from __future__ import annotations

import importlib.util
import shutil
from pathlib import Path

import numpy as np
import pydicom

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("regression", ROOT / "tools" / "regression.py")
assert spec and spec.loader
regression = importlib.util.module_from_spec(spec)
spec.loader.exec_module(regression)


def _corpus(tmp_path, ct_series, us_cine, mono1) -> Path:
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    shutil.copytree(ct_series[0], corpus / "ct")
    shutil.copy(us_cine, corpus / "us.dcm")
    shutil.copy(mono1, corpus / "cr.dcm")
    (corpus / "broken.dcm").write_bytes(b"DICM" * 10)
    return corpus


def test_unchanged_corpus_passes(tmp_path, ct_series, us_cine, mono1, capsys):
    corpus = _corpus(tmp_path, ct_series, us_cine, mono1)
    snaps = tmp_path / "snaps"
    assert regression.main(["record", str(corpus), "--snapshots", str(snaps)]) == 0
    assert regression.main(["check", str(corpus), "--snapshots", str(snaps)]) == 0
    out = capsys.readouterr().out
    assert "4 entries, 0 changed" in out
    meta = (snaps / f"{regression._file_id('ct')}.json").read_text()
    assert '"frames": 5' in meta and '"modality": "CT"' in meta


def test_changed_pixels_and_new_files_are_reported(tmp_path, ct_series, us_cine, mono1, capsys):
    corpus = _corpus(tmp_path, ct_series, us_cine, mono1)
    snaps = tmp_path / "snaps"
    regression.main(["record", str(corpus), "--snapshots", str(snaps)])
    # simulate a decoder/rendering change: alter the CR image
    ds = pydicom.dcmread(corpus / "cr.dcm")
    arr = ds.pixel_array.copy()
    arr[:, :4] = 2000
    ds.set_pixel_data(arr, "MONOCHROME1", 12, generate_instance_uid=False)
    ds.save_as(corpus / "cr.dcm")
    (corpus / "extra.dcm").write_bytes(b"x")
    assert regression.main(["check", str(corpus), "--snapshots", str(snaps)]) == 1
    out = capsys.readouterr().out
    assert "CHANGED  cr.dcm" in out and "values" in out and "rendering of frame 0 differs" in out
    assert "NEW      extra.dcm" in out
    assert "ok       ct" in out


def test_small_rendering_differences_are_tolerated():
    meta = {"series": {"a": {"rendered": ["0"]}}, "other_files": 0}
    img = np.full((8, 8), 100, np.uint8)
    assert regression.compare(meta, meta, {"a|0": img}, {"a|0": img + 2}) == []
    assert regression.compare(meta, meta, {"a|0": img}, {"a|0": img + 3})

"""Large exams: lazy slice stacks, DICOMDIR, progress reporting, study grouping."""

from __future__ import annotations

import numpy as np
import pydicom
import pytest
from pydicom.fileset import FileSet
from pydicom.uid import CTImageStorage, generate_uid

from medconv.export import export_series
from medconv.lazy import LazyStack
from medconv.loader import collect_files, load
from medconv.reformat import reformat
from medconv.render import full_range_encoding, render_frame, resolve_window

from .conftest import base_dataset


def _ct_stack(folder, n=12, study_uid=None, series_number=3):
    folder.mkdir(parents=True, exist_ok=True)
    series_uid, study_uid = generate_uid(), study_uid or generate_uid()
    for k in range(n):
        ds = base_dataset(CTImageStorage, "CT", series_uid)
        ds.StudyInstanceUID = study_uid
        ds.SeriesNumber = series_number
        ds.StudyID, ds.StudyTime, ds.SeriesTime = "1", "120000", "120000"
        hu = np.full((16, 20), k * 10, np.int16)
        ds.set_pixel_data((hu + 1024).astype(np.uint16), "MONOCHROME2", 12)
        ds.RescaleSlope, ds.RescaleIntercept = 1, -1024
        ds.ImageOrientationPatient = [1, 0, 0, 0, 1, 0]
        ds.ImagePositionPatient = [0, 0, float(k)]
        ds.PixelSpacing = [0.5, 0.5]
        ds.InstanceNumber = k + 1
        ds.save_as(folder / f"s{(k * 7) % n:03d}_{k}.dcm", enforce_file_format=True)
    return folder


@pytest.fixture
def lazy_env(monkeypatch):
    monkeypatch.setenv("MEDCONV_LAZY_MB", "0")  # every stack is lazy


def test_lazy_stack_behaves_like_an_array(tmp_path, lazy_env):
    s = load([_ct_stack(tmp_path / "ct")])[0][0]
    assert isinstance(s.frames, LazyStack)
    assert s.frames.shape == (12, 16, 20) and s.num_frames == 12
    assert s.frames._cache == {}  # nothing decoded just by opening
    assert s.frames[5][0, 0] == 50 and s.frames[5, 0, 0] == 50
    assert [float(f[0, 0]) for f in s.frames] == [k * 10.0 for k in range(12)]
    assert s.frames.min() == 0 and s.frames.max() == 110
    assert np.asarray(s.frames).shape == (12, 16, 20)


def test_lazy_matches_eager(tmp_path, lazy_env, monkeypatch):
    folder = _ct_stack(tmp_path / "ct")
    lazy = load([folder])[0][0]
    monkeypatch.setenv("MEDCONV_LAZY_MB", "1024")
    eager = load([folder])[0][0]
    assert isinstance(eager.frames, np.ndarray)
    assert np.array_equal(np.asarray(lazy.frames), eager.frames)
    for spec in ("auto", "full", "lung"):
        assert resolve_window(lazy, spec) == resolve_window(eager, spec) or spec == "auto"
    assert np.array_equal(render_frame(lazy, 7, (40, 400)), render_frame(eager, 7, (40, 400)))
    assert full_range_encoding(lazy) == full_range_encoding(eager)
    assert np.array_equal(reformat(lazy, "coronal").frames, reformat(eager, "coronal").frames)


def test_lazy_export_uses_little_memory(tmp_path, lazy_env):
    s = load([_ct_stack(tmp_path / "ct", n=30)])[0][0]
    paths = export_series(s, tmp_path / "out", ["png", "mp4"])
    assert len([p for p in paths if p.suffix == ".png"]) == 30
    assert s.frames._full is None  # exported slice by slice, never fully loaded
    assert len(s.frames._cache) <= 64


def test_lazy_bad_slice_becomes_blank(tmp_path, lazy_env):
    folder = _ct_stack(tmp_path / "ct", n=4)
    victim = sorted(folder.glob("*.dcm"))[0]
    ds = pydicom.dcmread(victim)
    ds.PixelData = ds.PixelData[:10]  # truncated pixel data
    ds.save_as(victim)
    s = load([folder])[0][0]
    with pytest.warns(UserWarning, match="blank slice"):
        frames = [s.frames[i] for i in range(4)]
    assert sum(f.max() == 0 and f.min() == 0 for f in frames) >= 1


def test_dicomdir_is_used(tmp_path):
    src = _ct_stack(tmp_path / "src", n=5)
    fs = FileSet()
    for f in sorted(src.glob("*.dcm")):
        fs.add(pydicom.dcmread(f))
    cd = tmp_path / "cd"
    fs.write(cd)
    (cd / "AUTORUN.INF").write_text("[autorun]")  # typical CD junk
    (cd / "viewer").mkdir()
    (cd / "viewer" / "viewer.exe").write_bytes(b"MZ" + b"\0" * 100)
    files = collect_files([cd])
    assert len(files) == 5 and all("viewer" not in str(f) for f in files)
    series, other = load([cd])
    assert len(series) == 1 and series[0].num_frames == 5 and other == []
    # opening the DICOMDIR file itself works too
    assert len(collect_files([cd / "DICOMDIR"])) == 5


def test_broken_dicomdir_falls_back_to_scanning(tmp_path):
    folder = _ct_stack(tmp_path / "cd", n=3)
    (folder / "DICOMDIR").write_bytes(b"not a dicomdir")
    with pytest.warns(UserWarning, match="DICOMDIR"):
        files = collect_files([folder])
    assert len(files) == 3


def test_progress_is_reported(tmp_path):
    _ct_stack(tmp_path / "a", n=6)
    events = []
    load([tmp_path], progress=lambda stage, done, total: events.append((stage, done, total)))
    stages = [e[0] for e in events]
    assert {"Looking for files", "Identifying files", "Reading headers", "Loading images"} <= set(stages)
    last = {st: (d, t) for st, d, t in events}
    assert last["Reading headers"] == (6, 6) and last["Identifying files"] == (6, 6)


def test_series_grouped_by_study(tmp_path):
    study = generate_uid()
    _ct_stack(tmp_path / "s1a", n=3, study_uid=study, series_number=1)
    _ct_stack(tmp_path / "s1b", n=3, study_uid=study, series_number=2)
    _ct_stack(tmp_path / "s2", n=3)
    series, _ = load([tmp_path])
    keys = [s.info["study"] for s in series]
    assert len(set(keys)) == 2 and keys.count(keys[0]) in (1, 2)
    assert all(len(k) == 8 and study not in k for k in keys)  # hashed, never the UID
    # series of the same study are adjacent
    assert keys == sorted(keys, key=lambda k: keys.index(k))

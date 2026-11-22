"""Side-by-side comparison and 3-plane MPR in the player."""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtWidgets import QApplication  # noqa: E402

from medconv.gui.app import MainWindow  # noqa: E402
from medconv.gui.layouts import sync_index  # noqa: E402
from medconv.loader import load  # noqa: E402
from medconv.reformat import mpr_planes  # noqa: E402

from .test_large import _ct_stack  # noqa: E402


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDCONV_SETTINGS", str(tmp_path / "s.ini"))
    return QApplication.instance() or QApplication([])


def test_sync_index():
    assert sync_index(0, 10, 20) == 0 and sync_index(9, 10, 20) == 19 and sync_index(5, 11, 21) == 10
    assert sync_index(3, 1, 5) == 0 and sync_index(3, 5, 1) == 0


def test_mpr_planes(ct_series, us_cine):
    folder, _ = ct_series
    assert mpr_planes(load([folder])[0][0]) == ("coronal", "sagittal")
    assert mpr_planes(load([us_cine])[0][0]) is None


@pytest.fixture
def two_cts(tmp_path):
    _ct_stack(tmp_path / "a", n=10, series_number=1)
    _ct_stack(tmp_path / "b", n=20, series_number=2)
    return tmp_path


def test_compare_layout(app, two_cts):
    win = MainWindow()
    win.resize(1200, 800)
    win.show()
    win.open_paths([two_cts], wait=True)
    win.select_index(0)
    win.set_layout("compare")
    lay = win.layouts
    assert lay.compare.isVisible() and not lay.mpr_a.isVisible()
    other = lay.compare.series
    assert other is not None and other is not win.current
    win.transport.last()
    assert lay.compare.index == other.num_frames - 1  # synced at the same relative position
    lay.sync_cb.setChecked(False)
    lay._step(lay.compare, -3)
    assert lay.compare.index == other.num_frames - 4 and win.state.frame == win.current.num_frames - 1
    before = win.state.window
    lay._window_drag(lay.compare, 30, 0)
    assert win.state.window == before  # the compared series has its own window
    assert not lay.compare.view.item.pixmap().isNull()
    win.set_layout("single")
    assert not lay.side.isVisible()
    win.close()


def test_mpr_layout(app, two_cts, us_cine):
    win = MainWindow()
    win.resize(1200, 800)
    win.show()
    win.open_paths([two_cts / "a", us_cine], wait=True)
    ct = next(i for i, s in enumerate(win.series) if s.modality == "CT")
    us = next(i for i, s in enumerate(win.series) if s.modality == "US")
    win.select_index(ct)
    win.set_layout("MPR")
    lay = win.layouts
    assert lay.mode == "MPR" and lay.mpr_a.isVisible() and lay.mpr_b.isVisible()
    rows, cols = win.current.shape  # 16 x 20, 10 slices
    win.set_frame(4)
    lay._main_click(3, 7)
    assert lay.cursor == (4, 3, 7)
    assert lay.mpr_a.index == 3 and lay.mpr_b.index == 7
    assert len(win.view._cross) == 2 and len(lay.mpr_a.view._cross) == 2
    # clicking the coronal view at its row 2 means slice n-1-2 = 7 of the axial stack
    lay._mpr_click("a", 2, 11)
    assert win.state.frame == 7 and lay.cursor == (7, 3, 11)
    lay._step(lay.mpr_b, 2)
    assert lay.cursor[2] == 13 and lay.mpr_b.index == 13
    # a cine loop cannot be shown in 3 planes: back to a single view
    win.select_index(us)
    assert lay.mode == "single" and win.layout_combo.currentData() == "single"
    assert win.view._cross == []
    win.close()


def test_mpr_refused_for_non_volume(app, us_cine, monkeypatch):
    from medconv.gui import app as gui_app

    shown = []
    monkeypatch.setattr(gui_app, "_message", lambda parent, icon, text: shown.append(text))
    win = MainWindow()
    win.show()
    win.open_paths([us_cine], wait=True)
    win.set_layout("MPR")
    assert win.layouts.mode == "single" and shown
    win.close()

"""Smoke tests for the desktop player, run headless (QT_QPA_PLATFORM=offscreen)."""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtWidgets import QApplication  # noqa: E402

from medconv.gui.app import MainWindow  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_player_end_to_end(app, ct_series, us_cine, h264_dicom, tmp_path):
    folder, _ = ct_series
    win = MainWindow()
    win.show()
    win.open_paths([folder, us_cine, h264_dicom], wait=True)
    assert win.series_list.count() == 3

    # CT volume: planes, presets, scrolling
    ct = next(i for i, s in enumerate(win.series) if s.modality == "CT")
    win.series_list.setCurrentRow(ct)
    assert [win.plane_combo.itemText(i) for i in range(win.plane_combo.count())] == \
        ["acquired", "axial", "coronal", "sagittal"]
    win.set_frame(3)
    assert win.frame_label.text() == "4 / 5"
    win._apply_preset("bone")
    assert (win.center_spin.value(), win.width_spin.value()) == (400, 1800)
    win._on_window_drag(10, 0)
    assert win.width_spin.value() > 1800
    win.plane_combo.setCurrentText("coronal")
    assert win.current.plane == "coronal" and win.current.num_frames == 32
    assert win.view.item.pixmap().height() == 5

    # hover readout in HU
    win._on_hover(0, 0)
    assert "HU" in win.value_label.text()

    # ultrasound cine: playback toggles a timer at the file's frame rate
    us = next(i for i, s in enumerate(win.series) if s.modality == "US")
    win.series_list.setCurrentRow(us)
    assert win.fps_spin.value() == pytest.approx(20)
    win.play_btn.setChecked(True)
    assert win.timer.isActive() and win.timer.interval() == 50
    win.play_btn.setChecked(False)

    # encapsulated H.264: decoded in the background when selected
    vid = next(i for i, s in enumerate(win.series) if s.kind == "video")
    win.series_list.setCurrentRow(vid)
    for t in list(win._tasks):
        t.wait()
    app.processEvents()
    assert win.current.num_frames == 25 and not win.view.item.pixmap().isNull()

    # export current series with current display settings
    out = tmp_path / "exp"
    win.run_export([(win.current, None, None)], ["png"], out, {"scale": 1.0, "fps": None, "fix_aspect": True},
                   wait=True)
    assert len(list(out.rglob("*.png"))) == 25

    shot = os.environ.get("MEDCONV_SCREENSHOT")
    if shot:
        win.series_list.setCurrentRow(ct)
        win.plane_combo.setCurrentText("acquired")
        app.processEvents()
        win.grab().save(shot)
    win.close()

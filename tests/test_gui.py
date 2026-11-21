"""Smoke tests for the desktop player, run headless (QT_QPA_PLATFORM=offscreen)."""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import Qt  # noqa: E402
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
    assert win.transport.frame_label.text() == "4 / 5"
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

    # ultrasound cine: transport bar uses the file's frame rate
    us = next(i for i, s in enumerate(win.series) if s.modality == "US")
    win.series_list.setCurrentRow(us)
    t = win.transport
    assert t.fps.value() == pytest.approx(20)
    t.play(1)
    assert t.direction == 1 and t._timer.isActive()
    t.pause()
    assert t.direction == 0 and not t._timer.isActive()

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
    for t_ in list(win._tasks):
        t_.wait()
    app.processEvents()
    assert len(list(out.rglob("*.png"))) == 25

    shot = os.environ.get("MEDCONV_SCREENSHOT")
    if shot:
        win.series_list.setCurrentRow(ct)
        win.plane_combo.setCurrentText("acquired")
        app.processEvents()
        win.grab().save(shot)
    win.close()


def _wait(app, ms):
    from PySide6.QtCore import QElapsedTimer

    clock = QElapsedTimer()
    clock.start()
    while clock.elapsed() < ms:
        app.processEvents()


@pytest.fixture
def player(app, us_cine):
    """Player with a 12-frame, 20 fps ultrasound cine loaded."""
    win = MainWindow()
    win.show()
    win.open_paths([us_cine], wait=True)
    yield win, win.transport
    win.close()


def test_transport_buttons_and_keys(app, player):
    win, t = player
    assert t.frame_label.text() == "1 / 12"
    t.fwd_btn.click()
    t.fwd_btn.click()
    assert win.state.frame == 2 and t.slider.value() == 2
    t.back_btn.click()
    assert win.state.frame == 1
    t.last_btn.click()
    assert win.state.frame == 11 and t.frame_label.text() == "12 / 12"
    t.first_btn.click()
    assert win.state.frame == 0
    t.step(10)
    t.stop_btn.click()  # stop = pause + back to the first frame
    assert win.state.frame == 0 and t.direction == 0
    assert t.time_label.text() == "00:00.00 / 00:00.60"


def test_slider_scrubbing_updates_image(app, player):
    win, t = player
    first = win.view.item.pixmap().toImage()
    t.slider.setValue(7)  # same path as dragging the handle
    assert win.state.frame == 7 and t.frame_label.text() == "8 / 12"
    assert win.view.item.pixmap().toImage() != first
    # clicking on the groove jumps there instead of paging
    from PySide6.QtCore import QPointF, QEvent
    from PySide6.QtGui import QMouseEvent

    t.slider.resize(400, 20)
    x = t.slider.width() - 2
    press = QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(x, 10), QPointF(x, 10),
                        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    t.slider.mousePressEvent(press)
    assert win.state.frame == 11


def test_hover_preview_shows_frame(app, player):
    win, t = player
    from PySide6.QtCore import QPoint

    t._on_hover(5, QPoint(200, 300))
    assert t.popup.isVisible() and t.popup.caption.text().startswith("6 / 12")
    pix = t.popup.image.pixmap()
    assert not pix.isNull() and max(pix.width(), pix.height()) <= 160
    t.slider.left.emit()
    assert not t.popup.isVisible()


def test_play_forward_reverse_loop_and_speed(app, player):
    win, t = player
    t.play(1)
    _wait(app, 250)  # 20 fps -> ~5 frames
    t.pause()
    assert 2 <= win.state.frame <= 8

    t.last()
    t.play(-1)
    _wait(app, 200)
    t.pause()
    assert win.state.frame < 11

    # no loop: playback stops on the last frame
    t.loop_btn.setChecked(False)
    t.speed.setCurrentIndex(4)  # 4x -> 80 fps
    t.first()
    t.play(1)
    _wait(app, 500)
    assert t.direction == 0 and win.state.frame == 11

    # pressing play at the end starts over
    t.play(1)
    assert t.direction == 1 and win.state.frame == 0
    t.pause()

    # loop: keeps going past the end
    t.loop_btn.setChecked(True)
    t.play(1)
    _wait(app, 400)  # ~32 frames at 80 fps over a 12-frame clip
    assert t.direction == 1
    t.pause()


def test_single_image_disables_transport(app, mono1):
    win = MainWindow()
    win.show()
    win.open_paths([mono1], wait=True)
    t = win.transport
    assert not t.play_btn.isEnabled() and not t.slider.isEnabled()
    t.play(1)
    assert t.direction == 0
    win.close()


def test_export_dialog_depth_options(app, ct_series, tmp_path, monkeypatch):
    from medconv.gui import app as gui_app

    shown = []
    monkeypatch.setattr(gui_app, "_message", lambda parent, icon, text: shown.append(text))
    folder, _ = ct_series
    win = MainWindow()
    win.show()
    win.open_paths([folder], wait=True)
    dlg = gui_app.ExportDialog(win, 1, str(tmp_path))
    dlg.formats["jpg"].setChecked(True)
    dlg.depth.setCurrentIndex(dlg.depth.findData("full"))
    assert not dlg.formats["jpg"].isChecked()  # JPEG cannot hold 16 bits
    assert not dlg.formats["mp4"].isChecked() and dlg.formats["png"].isChecked()
    out = tmp_path / "e"
    win.run_export([(win.current, win.state.window, None)], ["png", "mkv"], out,
                   {"scale": 1.0, "fps": None, "fix_aspect": True, "depth": "full", "video_codec": "auto"},
                   wait=True)
    for t_ in list(win._tasks):
        t_.wait()
    app.processEvents()
    names = sorted(p.suffix for p in win.last_export)
    assert ".mkv" in names and ".json" in names and names.count(".png") == 5
    win.close()

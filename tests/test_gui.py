"""Smoke tests for the desktop player, run headless (QT_QPA_PLATFORM=offscreen)."""

from __future__ import annotations

import os
import re

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from medconv.gui.app import MainWindow  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path, monkeypatch):
    """Never touch the real user settings; start from defaults (English, anonymize on)."""
    monkeypatch.setenv("MEDCONV_SETTINGS", str(tmp_path / "settings.ini"))
    from medconv.gui.settings import apply_language

    apply_language("en")
    yield
    apply_language("en")


def test_player_end_to_end(app, ct_series, us_cine, h264_dicom, tmp_path):
    folder, _ = ct_series
    win = MainWindow()
    win.show()
    win.open_paths([folder, us_cine, h264_dicom], wait=True)
    assert win.series_count() == 3

    # CT volume: planes, presets, scrolling
    ct = next(i for i, s in enumerate(win.series) if s.modality == "CT")
    win.select_index(ct)
    assert [win.plane_combo.itemText(i) for i in range(win.plane_combo.count())] == [
        "acquired",
        "axial",
        "coronal",
        "sagittal",
    ]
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
    win.select_index(us)
    t = win.transport
    assert t.fps.value() == pytest.approx(20)
    t.play(1)
    assert t.direction == 1 and t._timer.isActive()
    t.pause()
    assert t.direction == 0 and not t._timer.isActive()

    # encapsulated H.264: decoded in the background when selected
    vid = next(i for i, s in enumerate(win.series) if s.kind == "video")
    win.select_index(vid)
    win.wait_for_tasks()
    assert win.current.num_frames == 25 and not win.view.item.pixmap().isNull()

    # export current series with current display settings
    out = tmp_path / "exp"
    win.run_export(
        [(win.current, None, None)], ["png"], out, {"scale": 1.0, "fps": None, "fix_aspect": True}, wait=True
    )
    win.wait_for_tasks()
    assert len(list(out.rglob("*.png"))) == 25

    shot = os.environ.get("MEDCONV_SCREENSHOT")
    if shot:
        win.select_index(ct)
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
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent

    t.slider.resize(400, 20)
    x = t.slider.width() - 2
    press = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        QPointF(x, 10),
        QPointF(x, 10),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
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
    dlg.depth_box.setCurrentIndex(dlg.depth_box.findData("full"))
    assert not dlg.formats["jpg"].isChecked()  # JPEG cannot hold 16 bits
    assert not dlg.formats["mp4"].isChecked() and dlg.formats["png"].isChecked()
    out = tmp_path / "e"
    win.run_export(
        [(win.current, win.state.window, None)],
        ["png", "mkv"],
        out,
        {"scale": 1.0, "fps": None, "fix_aspect": True, "depth": "full", "video_codec": "auto"},
        wait=True,
    )
    win.wait_for_tasks()
    names = sorted(p.suffix for p in win.last_export)
    assert ".mkv" in names and ".json" in names and names.count(".png") == 5
    win.close()


def test_settings_defaults_and_persistence(app, tmp_path):
    from medconv.gui.settings import Settings, load_settings, save_settings

    s = load_settings()
    assert (s.language, s.anonymize, s.show_burned_text) == ("en", True, False)
    save_settings(Settings("it", False, True))
    assert load_settings() == Settings("it", False, True)
    stored = (tmp_path / "settings.ini").read_text()
    assert set(re.findall(r"^(\w+)=", stored, re.M)) == {"language", "anonymize", "show_burned_text", "accepted_terms"}
    assert "/" not in stored.replace("\\\\", "")  # no paths are ever stored


def test_viewer_hides_burned_in_text_by_default(app, us_with_text):
    from medconv.gui.settings import Settings

    win = MainWindow()
    win.show()
    win.open_paths([us_with_text], wait=True)
    img = win.view.item.pixmap().toImage()
    assert img.pixelColor(40, 2).red() == 0  # header text hidden
    assert img.pixelColor(40, 30).red() == 100  # image area visible
    win._on_hover(2, 40)
    assert "hidden area" in win.value_label.text()
    texts = [win.info_table.item(i, 1).text() for i in range(win.info_table.rowCount())]
    assert "hidden" in texts

    win.apply_settings(Settings(show_burned_text=True))
    assert win.view.item.pixmap().toImage().pixelColor(40, 2).red() == 250
    win.close()


def test_export_follows_anonymize_setting(app, us_with_text, tmp_path):
    import numpy as np
    from PIL import Image

    from medconv.gui import app as gui_app
    from medconv.gui.settings import Settings

    win = MainWindow(Settings(show_burned_text=True))  # viewer shows text, export still masks
    win.show()
    win.open_paths([us_with_text], wait=True)
    dlg = gui_app.ExportDialog(win, 1, str(tmp_path), anonymize=win.settings.anonymize)
    assert dlg.anonymize.isChecked()
    opts = {"scale": 1.0, "fps": None, "fix_aspect": True, "anonymize": dlg.anonymize.isChecked()}
    win.run_export([(win.current, None, None)], ["png"], tmp_path / "x", opts, wait=True)
    win.wait_for_tasks()
    png = sorted((tmp_path / "x").rglob("*.png"))[0]
    assert np.asarray(Image.open(png).convert("RGB"))[2, 40].max() == 0
    win.close()


def test_language_switch_rebuilds_window_and_keeps_series(app, ct_series):
    from PySide6.QtWidgets import QDialogButtonBox, QToolBar

    from medconv.gui.settings import Settings, SettingsDialog

    folder, _ = ct_series
    win = MainWindow()
    win.show()
    win.open_paths([folder], wait=True)
    win.set_frame(2)
    new = win.apply_settings(Settings(language="it"))
    assert new is not win and new.series is win.series
    tb = new.findChild(QToolBar)
    assert [a.text() for a in tb.actions() if a.text()][:2] == ["Apri file", "Apri cartella"]
    assert new.series_count() == 1 and new.current is not None
    assert new.state.frame == 2  # view state survives the switch
    assert "Non è un dispositivo medico" in new.windowTitle()
    assert new.plane_combo.itemText(2) == "coronale" and new.plane_combo.itemData(2) == "coronal"
    dlg = SettingsDialog(new, new.settings)
    cancel = dlg.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Cancel)
    assert cancel.text().replace("&", "") == "Annulla"  # Qt's own strings are translated too
    back = new.apply_settings(Settings(language="en"))
    assert "Not a medical device" in back.windowTitle()
    back.close()


def test_series_tree_groups_studies(app, tmp_path, us_cine, monkeypatch):
    from .test_large import _ct_stack

    monkeypatch.setenv("MEDCONV_LAZY_MB", "0")  # the CT is loaded lazily
    _ct_stack(tmp_path / "ct", n=8)
    win = MainWindow()
    win.show()
    win.open_paths([tmp_path / "ct", us_cine], wait=True)
    tree = win.series_tree
    assert tree.topLevelItemCount() == 2
    titles = [tree.topLevelItem(i).text(0) for i in range(2)]
    assert all(t.startswith("Study ") and "(1 series)" in t for t in titles)
    assert win.series_count() == 2
    for i in range(2):
        win.select_index(i)
        assert win.current is win.series[i]
    ct = next(i for i, s in enumerate(win.series) if s.modality == "CT")
    win.select_index(ct)
    win.transport.last()
    assert win.state.frame == 7 and not win.view.item.pixmap().isNull()
    tree.topLevelItem(0).setSelected(True)  # clicking a study header changes nothing
    win._on_tree_item(tree.topLevelItem(0))
    assert win.current is win.series[ct]
    win.close()


def test_nuclear_medicine_opens_with_a_colour_map(app, tmp_path):
    import numpy as np
    from pydicom.uid import generate_uid

    from .conftest import base_dataset

    ds = base_dataset("1.2.840.10008.5.1.4.1.1.20", "NM", generate_uid())
    ds.set_pixel_data(np.arange(4 * 16 * 16, dtype=np.uint16).reshape(4, 16, 16), "MONOCHROME2", 16)
    ds.save_as(tmp_path / "nm.dcm", enforce_file_format=True)
    win = MainWindow()
    win.show()
    win.open_paths([tmp_path / "nm.dcm"], wait=True)
    win.select_index(0)
    assert win.colormap_combo.currentData() == "hot iron"
    win.colormap_combo.setCurrentIndex(win.colormap_combo.findData("gray"))  # the user's choice is kept
    assert win.state.colormap == "gray"
    win.close()


@pytest.mark.parametrize("button", ["I accept", "Quit"])
def test_terms_must_be_accepted_at_first_start(app, button):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QMessageBox

    from medconv.gui.app import accept_terms

    def click():
        for w in QApplication.topLevelWidgets():
            if isinstance(w, QMessageBox) and w.isVisible():
                assert "not a medical device" in w.informativeText()
                assert "as is" in w.informativeText()
                next(b for b in w.buttons() if b.text() == button).click()
                return
        QTimer.singleShot(50, click)

    QTimer.singleShot(50, click)
    assert accept_terms() is (button == "I accept")


def test_accepted_terms_survive_the_settings_dialog(app):
    from medconv.gui.settings import Settings, SettingsDialog, load_settings, save_settings

    save_settings(Settings(accepted_terms="1"))
    dlg = SettingsDialog(None, load_settings())
    save_settings(dlg.result_settings())
    assert load_settings().accepted_terms == "1"

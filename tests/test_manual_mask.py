"""Manual masks: rectangles drawn by the user over burned-in text."""

from __future__ import annotations

import os

import numpy as np
import pydicom
import pytest
from PIL import Image

from medconv.anonymize import MASKED, anonymize_file
from medconv.cli import main
from medconv.export import export_series
from medconv.loader import load
from medconv.masking import apply_hide, mask_pixels, normalize_rect, parse_rect, visible
from medconv.reformat import reformat
from medconv.render import render_frame


def test_rect_parsing_and_clipping():
    assert parse_rect("30, 5, 10,1") == (10, 1, 30, 5)
    assert normalize_rect((-5, -5, 100, 100), (40, 60)) == (0, 0, 59, 39)
    for bad in ("1,2,3", "a,b,c,d", "-1,0,3,4"):
        with pytest.raises(ValueError):
            parse_rect(bad)
    with pytest.raises(ValueError):
        normalize_rect((70, 0, 80, 5), (40, 60))


def test_hide_and_visible():
    img = np.full((6, 8), 9, np.uint8)
    out = apply_hide(img, [(1, 1, 2, 3)])
    assert out[1:4, 1:3].max() == 0 and out.sum() == 9 * (48 - 6) and img.min() == 9
    stack = np.full((2, 6, 8), 9, np.uint8)
    assert apply_hide(stack, [(0, 0, 0, 0)], multiframe=True)[:, 0, 0].max() == 0
    both = mask_pixels(img, [(0, 0, 3, 5)], [(0, 0, 1, 1)])
    assert both[:, 4:].max() == 0 and both[0, 0] == 0 and both[3, 3] == 9
    vis = visible((6, 8), [(0, 0, 3, 5)], [(0, 0, 1, 1)])
    assert not vis[0, 0] and vis[3, 3] and not vis[0, 7]


def test_manual_mask_on_ultrasound_without_regions(us_cine, tmp_path):
    s = load([us_cine])[0][0]  # 40x60, no Ultrasound Regions
    s.hide_regions.append((0, 0, 59, 9))
    assert s.can_mask
    assert render_frame(s, 11, mask=True)[0:10].max() == 0
    assert render_frame(s, 11, mask=True)[20, 20] > 0
    notes: list[str] = []
    png = sorted(export_series(s, tmp_path, ["png"], fix_aspect=False, notes=notes))[-1]
    arr = np.asarray(Image.open(png))
    assert arr[0:10].max() == 0 and arr[20, 20] > 0
    assert not any("could not be removed" in n for n in notes)  # the user took care of it
    plain = sorted(export_series(s, tmp_path / "off", ["png"], fix_aspect=False, anonymize=False))[-1]
    assert np.asarray(Image.open(plain))[0:10].max() > 0


def test_manual_masks_combine_with_regions_and_scale(us_with_text, tmp_path):
    s = load([us_with_text])[0][0]
    s.hide_regions.append((10, 12, 29, 21))  # text drawn inside the image area
    png = sorted(export_series(s, tmp_path, ["png"], scale=2))[0]
    arr = np.asarray(Image.open(png).convert("RGB"))
    assert arr[4, 80].max() < 10  # header (outside the regions)
    assert arr[30, 30].max() < 10  # manual mask, scaled with the image
    assert abs(int(arr[80, 100].mean()) - 100) < 15


def test_manual_masks_in_video_export(us_cine, tmp_path):
    from medconv.video import iter_video_frames

    s = load([us_cine])[0][0]
    s.hide_regions.append((0, 30, 59, 39))
    mp4 = export_series(s, tmp_path, ["mp4"], fix_aspect=False)[0]
    last = list(iter_video_frames(mp4))[-1]
    assert last[32:38].max() < 12 and last[10].mean() > 150


def test_reformat_drops_manual_masks(ct_series):
    folder, _ = ct_series
    s = load([folder])[0][0]
    s.hide_regions.append((0, 0, 5, 5))
    assert reformat(s, "coronal").hide_regions == []


def test_cli_convert_and_anonymize_masks(us_cine, tmp_path, capsys):
    out = tmp_path / "c"
    assert main(["convert", str(us_cine), "-o", str(out), "-f", "png", "--no-aspect", "--mask", "0,0,59,9"]) == 0
    png = sorted(out.rglob("*.png"))[-1]
    assert np.asarray(Image.open(png))[0:10].max() == 0
    assert anonymize_file(us_cine, tmp_path / "a.dcm", extra_masks=[(0, 0, 59, 9)]) == MASKED
    arr = pydicom.dcmread(tmp_path / "a.dcm").pixel_array
    assert arr[:, 0:10].max() == 0 and arr[-1, 20:].min() > 0
    assert main(["anonymize", str(us_cine), "-o", str(tmp_path / "an"), "--mask", "0,0,59,9"]) == 0
    assert pydicom.dcmread(next((tmp_path / "an").glob("*.dcm"))).pixel_array[:, 0:10].max() == 0


def test_cli_rejects_malformed_mask(us_cine, tmp_path):
    with pytest.raises(SystemExit):
        main(["convert", str(us_cine), "-o", str(tmp_path), "--mask", "1,2,3"])


def test_player_draw_undo_copy_masks(us_cine, tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    monkeypatch.setenv("MEDCONV_SETTINGS", str(tmp_path / "s.ini"))
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication

    from medconv.gui.app import MainWindow

    app = QApplication.instance() or QApplication([])
    second = tmp_path / "second.dcm"
    ds = pydicom.dcmread(us_cine)
    ds.SeriesInstanceUID = pydicom.uid.generate_uid()
    ds.save_as(second)
    win = MainWindow()
    win.resize(900, 700)
    win.show()
    win.open_paths([us_cine, second], wait=True)
    s = win.current
    win.mask_act.setChecked(True)
    view = win.view

    def to_view(x, y):  # image pixel -> viewport position
        return QPointF(view.mapFromScene(view.item.mapToScene(QPointF(x, y))))

    for kind, (x, y) in (
        (QEvent.Type.MouseButtonPress, (2, 2)),
        (QEvent.Type.MouseMove, (40, 8)),
        (QEvent.Type.MouseButtonRelease, (40, 8)),
    ):
        pos = to_view(x, y)
        button = Qt.MouseButton.LeftButton
        buttons = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseButtonRelease else button
        ev = QMouseEvent(kind, pos, view.viewport().mapToGlobal(pos), button, buttons, Qt.KeyboardModifier.NoModifier)
        {
            QEvent.Type.MouseButtonPress: view.mousePressEvent,
            QEvent.Type.MouseMove: view.mouseMoveEvent,
            QEvent.Type.MouseButtonRelease: view.mouseReleaseEvent,
        }[kind](ev)
    app.processEvents()
    assert len(s.hide_regions) == 1
    x0, y0, x1, y1 = s.hide_regions[0]
    assert x0 <= 3 and y0 <= 3 and 38 <= x1 <= 42 and 6 <= y1 <= 10
    assert win.view.item.pixmap().toImage().pixelColor(20, 5).red() == 0
    assert len(view._outlines) == 1
    win.copy_masks_to_same_size()
    other = next(x for x in win.series if x is not s)
    assert other.hide_regions == s.hide_regions
    win.undo_mask()
    assert s.hide_regions == [] and view._outlines == []
    win.close()

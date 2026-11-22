"""Colour maps, thick-slab projections and DICOM overlays (viewer and export)."""

from __future__ import annotations

import os

import numpy as np
import pydicom
import pytest
from PIL import Image

from medconv.cli import main
from medconv.colormaps import COLORMAPS, apply_colormap, lut
from medconv.export import ViewOptions, export_series
from medconv.loader import load
from medconv.render import Slab, project, render_frame, resolve_window, slab_range


def test_colormaps():
    for name in COLORMAPS:
        t = lut(name)
        assert t.shape == (256, 3) and t.dtype == np.uint8
    assert tuple(lut("hot")[0]) == (0, 0, 0) and tuple(lut("hot")[255]) == (255, 255, 255)
    assert tuple(lut("viridis")[0]) == (68, 1, 84) and tuple(lut("viridis")[255]) == (253, 231, 37)
    gray = np.array([[0, 128, 255]], np.uint8)
    assert apply_colormap(gray, "gray") is gray
    assert apply_colormap(gray, "rainbow").shape == (1, 3, 3)
    with pytest.raises(KeyError):
        lut("nope")


def test_slab_parse_and_range(ct_series):
    assert Slab.parse("mip:10") == Slab("mip", 10.0)
    assert Slab.parse("MinIP:all") == Slab("minip", None)
    for bad in ("max:5", "mip:-1", "mip:x"):
        with pytest.raises(ValueError):
            Slab.parse(bad)
    folder, _ = ct_series
    s = load([folder])[0][0]  # 5 slices, 2.5 mm apart
    assert slab_range(s, 2, Slab("mip", 7.5)) == (1, 3)
    assert slab_range(s, 0, Slab("mip", 7.5)) == (0, 2)
    assert slab_range(s, 4, Slab("mip", None)) == (0, 4)


def test_projections_match_numpy(ct_series):
    folder, _ = ct_series
    s = load([folder])[0][0]
    rng = np.random.default_rng(3)
    s.frames = rng.normal(0, 100, s.frames.shape).astype(np.float32)
    stack = s.frames[1:4]
    assert np.allclose(project(s, 2, Slab("mip", 7.5)), stack.max(0))
    assert np.allclose(project(s, 2, Slab("minip", 7.5)), stack.min(0))
    assert np.allclose(project(s, 2, Slab("mean", 7.5)), stack.mean(0), atol=1e-4)
    window = (0.0, 400.0)
    mip = render_frame(s, 2, window, slab=Slab("mip", 7.5))
    plain = render_frame(s, 2, window)
    assert (mip >= plain).all() and (mip > plain).any()


def test_projection_on_lazy_stack(tmp_path, monkeypatch):
    from .test_large import _ct_stack

    folder = _ct_stack(tmp_path / "ct", n=9)
    monkeypatch.setenv("MEDCONV_LAZY_MB", "0")
    lazy = load([folder])[0][0]
    monkeypatch.setenv("MEDCONV_LAZY_MB", "1024")
    eager = load([folder])[0][0]
    for slab in (Slab("mip", 3), Slab("mean", None)):
        assert np.allclose(project(lazy, 4, slab), project(eager, 4, slab))
    assert lazy.frames._full is None  # projected slice by slice


def test_whole_volume_projection_exports_one_image(ct_series, tmp_path):
    folder, _ = ct_series
    s = load([folder])[0][0]
    paths = export_series(s, tmp_path, ["png"], view=ViewOptions(slab=Slab("mip", None)))
    assert len(paths) == 1
    full = export_series(s, tmp_path / "f", ["png"], depth="full", view=ViewOptions(slab=Slab("mip", None)))
    meta = __import__("json").loads(next(p for p in full if p.suffix == ".json").read_text())
    assert meta["projection"] == "mip" and meta["slab_mm"] == "all"


def test_colormap_export(ct_series, tmp_path):
    folder, _ = ct_series
    s = load([folder])[0][0]
    png = export_series(s, tmp_path, ["png"], view=ViewOptions(colormap="hot"))[0]
    assert Image.open(png).mode == "RGB"
    notes: list[str] = []
    export_series(s, tmp_path / "d", ["png"], depth="16", view=ViewOptions(colormap="hot"), notes=notes)
    assert any("8-bit" in n for n in notes)


@pytest.fixture
def overlay_file(pydicom_samples):
    return pydicom_samples / "examples_overlay.dcm"


def test_overlays_drawn_only_on_request(overlay_file, tmp_path):
    s = load([overlay_file])[0][0]
    assert s.overlay_fn is not None
    plane = s.overlay_fn(0)
    assert plane.shape == s.shape and plane.sum() > 100
    win = resolve_window(s, None)  # the window exports use by default
    off = render_frame(s, 0, win)
    on = render_frame(s, 0, win, overlays=True)
    assert (on[plane] == 255).all() and not np.array_equal(on, off)
    default = np.asarray(Image.open(export_series(s, tmp_path / "a", ["png"])[0]))
    assert np.array_equal(default, off)  # exports leave overlays out unless asked
    drawn = np.asarray(Image.open(export_series(s, tmp_path / "b", ["png"], view=ViewOptions(overlays=True))[0]))
    assert np.array_equal(drawn, on)


def test_masks_cover_overlays(overlay_file):
    s = load([overlay_file])[0][0]
    ys, xs = np.nonzero(s.overlay_fn(0))
    s.hide_regions.append((int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())))
    img = render_frame(s, 0, (0, 4000), overlays=True, mask=True)
    assert img[ys, xs].max() == 0


def test_stack_overlays(tmp_path, ct_series):
    folder, _ = ct_series
    files = sorted(folder.glob("*.dcm"))
    for f in files:
        ds = pydicom.dcmread(f)
        bits = np.zeros((32, 48), np.uint8)
        bits[2:5, 2:10] = 1
        ds.add_new(0x60000010, "US", 32)
        ds.add_new(0x60000011, "US", 48)
        ds.add_new(0x60000040, "CS", "G")
        ds.add_new(0x60000050, "SS", [1, 1])
        ds.add_new(0x60000100, "US", 1)
        ds.add_new(0x60000102, "US", 0)
        ds.add_new(0x60003000, "OW", np.packbits(bits.ravel(), bitorder="little").tobytes())
        ds.save_as(f)
    s = load([folder])[0][0]
    assert s.overlay_fn is not None and s.overlay_fn(3)[3, 5] and not s.overlay_fn(3)[20, 20]


def test_cli_view_flags(ct_series, tmp_path):
    folder, _ = ct_series
    out = tmp_path / "o"
    assert (
        main(["convert", str(folder), "-o", str(out), "-f", "png", "--colormap", "viridis", "--slab", "mip:all"]) == 0
    )
    pngs = list(out.rglob("*.png"))
    assert len(pngs) == 1 and Image.open(pngs[0]).mode == "RGB"
    with pytest.raises(SystemExit):
        main(["convert", str(folder), "-o", str(out), "--slab", "max:3"])


def test_player_view_controls(ct_series, us_cine, tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    monkeypatch.setenv("MEDCONV_SETTINGS", str(tmp_path / "s.ini"))
    from PySide6.QtWidgets import QApplication

    from medconv.gui.app import MainWindow

    app = QApplication.instance() or QApplication([])
    folder, _ = ct_series
    win = MainWindow()
    win.show()
    win.open_paths([folder, us_cine], wait=True)
    ct = next(i for i, s in enumerate(win.series) if s.modality == "CT")
    us = next(i for i, s in enumerate(win.series) if s.modality == "US")
    win.select_index(ct)
    assert win.projection_combo.isEnabled() and not win.overlays_cb.isEnabled()
    win.colormap_combo.setCurrentIndex(win.colormap_combo.findData("hot"))
    assert win.view.item.pixmap().toImage().isGrayscale() is False
    win.projection_combo.setCurrentIndex(win.projection_combo.findData("mip"))
    assert win.state.view_options().slab == Slab("mip", 10.0)
    win.select_index(us)
    assert not win.projection_combo.isEnabled()  # cine: no slab projection
    win.select_index(ct)
    assert win.colormap_combo.currentData() == "hot"  # remembered per series
    win.close()
    app.processEvents()


def test_default_colormap_by_modality():
    from medconv.colormaps import default_colormap

    assert default_colormap("PT") == default_colormap("NM") == "hot iron"
    assert default_colormap("CT") == default_colormap("US") == "gray"

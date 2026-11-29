"""High bit-depth export: 16-bit windowed, full-range lossless, float, 10-bit/lossless video."""

from __future__ import annotations

import json

import numpy as np
import pytest
from PIL import Image

from tomolux.cli import main
from tomolux.export import export_series, plan_export
from tomolux.loader import load
from tomolux.video import read_gray16


def _sidecar(paths):
    return json.loads(next(p for p in paths if p.suffix == ".json").read_text())


def _decode(png, meta):
    return np.asarray(Image.open(png)).astype(np.float64) * meta["slope"] + meta["intercept"]


def test_full_range_png_is_lossless_hu(ct_series, tmp_path):
    folder, expected = ct_series
    s = load([folder])[0][0]
    paths = export_series(s, tmp_path, ["png"], depth="full")
    meta = _sidecar(paths)
    assert meta["lossless"] and meta["units"] == "HU" and meta["slope"] == 1.0
    pngs = sorted(p for p in paths if p.suffix == ".png")
    assert len(pngs) == 5
    for png, frame in zip(pngs, s.frames, strict=True):
        assert Image.open(png).mode == "I;16"
        assert np.array_equal(_decode(png, meta), frame)


def test_full_range_keeps_positive_integers_unchanged(us_cine, mono1, tmp_path):
    s = load([mono1])[0][0]  # 12-bit CR, MONOCHROME1, values 0..4095
    paths = export_series(s, tmp_path, ["png"], depth="full")
    meta = _sidecar(paths)
    assert meta["intercept"] == 0.0 and meta["display_inverted"] is True
    arr = np.asarray(Image.open(next(p for p in paths if p.suffix == ".png")))
    assert arr[0, 0] == 0 and arr[0, 15] == 4095  # stored values, not inverted


def test_full_range_fractional_values_are_scaled(us_cine, tmp_path):
    s = load([us_cine])[0][0]
    s.frames = s.frames.astype(np.float32) * 0.013 + 1.5  # e.g. PET/dose-like data
    s.is_color = False
    paths = export_series(s, tmp_path, ["png"], depth="full", fix_aspect=False)
    meta = _sidecar(paths)
    assert meta["lossless"] is False
    pngs = sorted(p for p in paths if p.suffix == ".png")
    err = max(np.abs(_decode(p, meta) - f).max() for p, f in zip(pngs, s.frames, strict=True))
    assert err <= meta["slope"] / 2 + 1e-6


def test_float_tiff_is_exact(ct_series, tmp_path):
    folder, _ = ct_series
    s = load([folder])[0][0]
    paths = export_series(s, tmp_path, ["auto"], depth="float")
    tiffs = sorted(p for p in paths if p.suffix == ".tiff")
    assert len(tiffs) == 5
    for t, frame in zip(tiffs, s.frames, strict=True):
        arr = np.asarray(Image.open(t))
        assert arr.dtype == np.float32 and np.array_equal(arr, frame)


def test_windowed_16_bit_has_more_levels_than_8(ct_series, tmp_path):
    folder, _ = ct_series
    s = load([folder])[0][0]
    s.frames = np.stack([np.tile(np.linspace(-200, 300, 1000, dtype=np.float32), (4, 1))] * 5)  # 0.5 HU steps
    p8 = export_series(s, tmp_path / "a", ["png"], window=(50, 520), fix_aspect=False)[0]
    p16 = [
        p
        for p in export_series(s, tmp_path / "b", ["png"], window=(50, 520), depth="16", fix_aspect=False)
        if p.suffix == ".png"
    ][0]
    a8, a16 = np.asarray(Image.open(p8)), np.asarray(Image.open(p16))
    assert a16.dtype == np.uint16 and a16.max() > 255
    assert len(np.unique(a8[0])) <= 256
    assert len(np.unique(a16[0])) == 1000  # every 0.5 HU step kept distinct
    assert np.all(np.diff(a16[0].astype(int)) > 0)  # monotone


def test_lossless_mkv_matches_png(ct_series, tmp_path):
    folder, _ = ct_series
    s = load([folder])[0][0]
    paths = export_series(s, tmp_path, ["png", "mkv"], depth="full")
    mkv = next(p for p in paths if p.suffix == ".mkv")
    video = read_gray16(mkv)
    pngs = sorted(p for p in paths if p.suffix == ".png")
    assert video.shape[0] == 5
    for frame, png in zip(video, pngs, strict=True):
        assert np.array_equal(frame, np.asarray(Image.open(png)))


def test_hevc_10_bit_video(ct_series, tmp_path):
    folder, _ = ct_series
    s = load([folder])[0][0]
    s.frames = np.stack([np.tile(np.linspace(0, 1023, 512, dtype=np.float32), (32, 1))] * 5)
    paths = export_series(s, tmp_path, ["mp4"], window=(511.5, 1024), depth="16", fix_aspect=False)
    mp4 = next(p for p in paths if p.suffix == ".mp4")
    levels = len(np.unique(read_gray16(mp4)[0][16]))
    assert levels > 400  # 8-bit video could hold at most 256


@pytest.mark.parametrize(
    "fmts,depth,codec,msg",
    [
        (["png"], "float", "auto", "only available as TIFF"),
        (["mkv"], "8", "h264", "ffv1"),
        (["mp4"], "16", "h264", "H.264 is 8-bit"),
        (["mp4"], "full", "ffv1", "MKV"),
    ],
)
def test_impossible_combinations_are_explained(ct_series, fmts, depth, codec, msg):
    folder, _ = ct_series
    s = load([folder])[0][0]
    with pytest.raises(ValueError, match=msg):
        plan_export(s, fmts, depth, codec)


def test_colour_falls_back_to_8_bit_with_note(pydicom_samples, tmp_path):
    s = load([pydicom_samples / "examples_ybr_color.dcm"])[0][0]
    notes: list[str] = []
    paths = export_series(s, tmp_path, ["png"], depth="full", notes=notes)
    assert notes and "8-bit" in notes[0]
    assert all(p.suffix == ".png" for p in paths)  # no sidecar at depth 8


def test_exact_depths_do_not_resample(us_cine, tmp_path):
    s = load([us_cine])[0][0]  # pixel aspect 2.0
    notes: list[str] = []
    paths = export_series(s, tmp_path, ["png"], depth="full", scale=3, notes=notes)
    png = next(p for p in paths if p.suffix == ".png")
    assert Image.open(png).size == (60, 40) and any("no resize" in n for n in notes)
    assert _sidecar(paths)["resampled"] is False


def test_cli_depth_and_sidecar_has_no_patient_data(ct_series, tmp_path):
    folder, _ = ct_series
    out = tmp_path / "o"
    assert main(["convert", str(folder), "-o", str(out), "-d", "full"]) == 0
    suffixes = sorted({p.suffix for p in out.rglob("*") if p.is_file()})
    assert suffixes == [".json", ".mkv", ".png"]
    text = next(out.glob("*.json")).read_text()
    assert "Rossi" not in text and "PID" not in text and "Ospedale" not in text
    out2 = tmp_path / "o2"  # an 8-bit-only format next to a 16-bit one: written at depth 8, no failure
    assert main(["convert", str(folder), "-o", str(out2), "-d", "16", "-f", "png", "-f", "jpg"]) == 0
    assert len(list(out2.rglob("*.jpg"))) == 5 and len(list(out2.rglob("*.png"))) == 5
    png = next(out2.rglob("*.png"))
    assert Image.open(png).mode.startswith("I")  # still 16-bit


def test_eight_bit_formats_are_written_at_depth_8(ct_series):
    folder, _ = ct_series
    s = load([folder])[0][0]
    plan = plan_export(s, ["png", "jpg", "gif"], "16")
    assert plan.formats == ["png"] and plan.depth == "16" and plan.eight_bit == ["jpg", "gif"]
    only = plan_export(s, ["jpg"], "full")
    assert only.formats == ["jpg"] and only.depth == "8"


@pytest.mark.parametrize("w,h", [(48, 32), (128, 8), (1, 1), (33, 17), (500, 3)])
def test_hevc_odd_sizes_do_not_crash(tmp_path, w, h):
    from tomolux.video import VideoWriter

    vw = VideoWriter(tmp_path / "v.mp4", w, h, 10, "h265", sixteen_bit=True)
    for v in (0, 30000, 65535):
        vw.add(np.full((h, w), v, np.uint16))
    vw.close()
    assert read_gray16(tmp_path / "v.mp4").shape[0] == 3

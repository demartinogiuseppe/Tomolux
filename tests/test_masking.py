"""Burned-in text masking in ultrasound images (Ultrasound Regions)."""

from __future__ import annotations

import numpy as np
import pydicom
import pytest
from PIL import Image
from pydicom.uid import RLELossless, UltrasoundMultiFrameImageStorage

from medconv.anonymize import MASKED, UNMASKED, anonymize_file
from medconv.cli import main
from medconv.export import export_series
from medconv.loader import load
from medconv.masking import AVAILABLE, UNAVAILABLE, apply_mask, ultrasound_regions
from medconv.render import render_frame

from .conftest import add_us_regions, base_dataset


def test_regions_parsed_and_validated():
    ds = base_dataset(UltrasoundMultiFrameImageStorage, "US")
    add_us_regions(ds, [(10, 12, 69, 51), (0, 52, 79, 59)])
    regions, reason = ultrasound_regions(ds, 60, 80)
    assert regions == [(10, 12, 69, 51), (0, 52, 79, 59)] and reason == ""
    add_us_regions(ds, [(84, 31, 595, 414)])  # stale coordinates from a larger original
    assert ultrasound_regions(ds, 240, 320)[0] is None
    add_us_regions(ds, [(0, 0, 80, 60)])  # exclusive maxima are accepted and clipped
    assert ultrasound_regions(ds, 60, 80)[0] == [(0, 0, 79, 59)]
    del ds.SequenceOfUltrasoundRegions
    assert ultrasound_regions(ds, 60, 80) == (None, "no Ultrasound Regions in the file")


def test_apply_mask_shapes():
    regions = [(1, 1, 2, 2)]
    gray = np.full((4, 4), 9, np.uint8)
    rgb = np.full((4, 4, 3), 9, np.uint8)
    stack = np.full((3, 4, 4), 9, np.uint16)
    for arr, multi in ((gray, False), (rgb, False), (stack, True)):
        out = apply_mask(arr, regions, multiframe=multi)
        assert out.shape == arr.shape and arr.max() == 9  # input untouched
    assert apply_mask(gray, regions).sum() == 4 * 9
    assert apply_mask(rgb, regions).sum() == 4 * 9 * 3
    assert apply_mask(stack, regions, multiframe=True).sum() == 3 * 4 * 9  # width 4 is not RGBA


def test_loader_marks_series(us_with_text, us_cine):
    s = load([us_with_text])[0][0]
    assert s.mask_status == AVAILABLE and s.can_mask
    plain = load([us_cine])[0][0]  # ultrasound without regions
    assert plain.mask_status == UNAVAILABLE and not plain.can_mask


def test_render_mask_option(us_with_text):
    s = load([us_with_text])[0][0]
    shown = render_frame(s, 0)
    hidden = render_frame(s, 0, mask=True)
    assert shown[2, 40, 0] == 250 and hidden[2, 40, 0] == 0  # header text removed
    assert hidden[30, 40, 0] == 100  # image area kept


@pytest.mark.parametrize("fmt", ["png", "mp4", "gif"])
def test_export_masks_by_default(us_with_text, tmp_path, fmt):
    s = load([us_with_text])[0][0]
    out = export_series(s, tmp_path / "on", [fmt], fix_aspect=False)
    frame = _first_frame(out[0] if fmt != "png" else sorted(out)[0])
    assert frame[2, 40].max() < 20 and frame[57, 5].max() < 20  # text gone (video: allow codec noise)
    assert abs(int(frame[30, 40].mean()) - 100) < 15
    out = export_series(s, tmp_path / "off", [fmt], fix_aspect=False, anonymize=False)
    frame = _first_frame(out[0] if fmt != "png" else sorted(out)[0])
    assert frame[2, 40].max() > 200  # kept when anonymization is off


def _first_frame(path):
    if path.suffix == ".mp4":
        from medconv.video import iter_video_frames

        return next(iter_video_frames(path))
    return np.asarray(Image.open(path).convert("RGB"))


def test_masking_happens_before_resampling(us_with_text, tmp_path):
    s = load([us_with_text])[0][0]
    png = sorted(export_series(s, tmp_path, ["png"], scale=2))[0]
    arr = np.asarray(Image.open(png).convert("RGB"))
    assert arr.shape[:2] == (120, 160) and arr[4, 80].max() < 10


def test_unmaskable_series_gets_a_note(us_cine, tmp_path):
    s = load([us_cine])[0][0]
    notes: list[str] = []
    export_series(s, tmp_path, ["png"], notes=notes)
    assert any("could not be removed automatically" in n for n in notes)


def test_anonymize_masks_pixel_data(us_with_text, tmp_path):
    status = anonymize_file(us_with_text, tmp_path / "a.dcm", salt="x")
    assert status == MASKED
    ds = pydicom.dcmread(tmp_path / "a.dcm")
    arr = ds.pixel_array
    assert arr.shape == (6, 60, 80, 3)
    assert arr[:, 0:8].max() == 0 and arr[:, 55:60, 0:20].max() == 0
    assert (arr[:, 12:52, 10:70] == 100).all()
    assert "burned-in text blacked out" in ds.DeidentificationMethod
    assert "dates remove" in ds.DeidentificationMethod  # the options are kept too
    assert ds.BurnedInAnnotation == "NO"
    assert str(ds.PatientName).startswith("ANON-")  # per-patient pseudonym by default
    # --keep-pixels leaves the image alone and reports it, in the log and in the file
    assert anonymize_file(us_with_text, tmp_path / "b.dcm", mask_pixels=False) == UNMASKED
    b = pydicom.dcmread(tmp_path / "b.dcm")
    assert b.pixel_array[:, 0:8].max() == 250 and b.BurnedInAnnotation == "YES"


def test_anonymize_masks_compressed_ultrasound(tmp_path):
    ds = base_dataset(UltrasoundMultiFrameImageStorage, "US")
    frames = np.full((3, 40, 50), 200, np.uint8)
    frames[:, 10:30, 10:40] = 90
    ds.set_pixel_data(frames, "MONOCHROME2", 8)
    add_us_regions(ds, [(10, 10, 39, 29)])
    ds.compress(RLELossless)
    src = tmp_path / "rle.dcm"
    ds.save_as(src, enforce_file_format=True)
    assert anonymize_file(src, tmp_path / "out.dcm") == MASKED
    out = pydicom.dcmread(tmp_path / "out.dcm").pixel_array
    assert out[:, 0:10].max() == 0 and (out[:, 10:30, 10:40] == 90).all()


def test_cli_defaults(us_with_text, tmp_path, capsys):
    assert main(["convert", str(us_with_text), "-o", str(tmp_path / "c"), "-f", "png"]) == 0
    assert "burned-in text masked" in capsys.readouterr().out
    png = sorted((tmp_path / "c").rglob("*.png"))[0]
    assert np.asarray(Image.open(png).convert("RGB"))[2, 40].max() == 0
    assert main(["convert", str(us_with_text), "-o", str(tmp_path / "d"), "-f", "png", "--no-anonymize"]) == 0
    png = sorted((tmp_path / "d").rglob("*.png"))[0]
    assert np.asarray(Image.open(png).convert("RGB"))[2, 40].max() == 250
    assert main(["anonymize", str(us_with_text), "-o", str(tmp_path / "e")]) == 0
    assert "burned-in text removed" in capsys.readouterr().out


def test_stills_with_different_layouts_are_not_stacked(tmp_path):
    """Single-frame stills of one series are stacked only when their masking is the same.

    The second layout has text where the first layout's image region is: if the two were
    stacked, the masking of the first image would leave that text visible.
    """
    from pydicom.uid import UltrasoundImageStorage, generate_uid

    series_uid = generate_uid()
    layouts = {"a": (10, 12, 69, 51), "b": (10, 30, 69, 59)}
    for n, (name, region) in enumerate([("a", 0), ("b", 1), ("a", 2), ("b", 3)]):
        ds = base_dataset(UltrasoundImageStorage, "US", series_uid)
        x0, y0, x1, y1 = layouts[name]
        img = np.full((60, 80), 250, np.uint8)  # 'text' everywhere ...
        img[y0 : y1 + 1, x0 : x1 + 1] = 100  # ... except inside this image's region
        ds.set_pixel_data(img, "MONOCHROME2", 8)
        ds.InstanceNumber = region
        add_us_regions(ds, [layouts[name]])
        ds.save_as(tmp_path / f"{n}.dcm", enforce_file_format=True)
    series, _ = load([tmp_path])
    assert sorted(s.num_frames for s in series) == [2, 2]
    for s in series:
        assert s.mask_status == AVAILABLE
        for i in range(s.num_frames):
            shown = render_frame(s, i, mask=True)
            assert shown.max() <= 100  # no 'text' left in any frame


def test_colour_stills_of_a_series_are_stacked(tmp_path):
    """RGB stills of one series with the same layout become one browsable series."""
    from pydicom.uid import UltrasoundImageStorage, generate_uid

    series_uid = generate_uid()
    for n in range(4):
        ds = base_dataset(UltrasoundImageStorage, "US", series_uid)
        img = np.zeros((60, 80, 3), np.uint8)
        img[12:52, 10:70] = (n * 40, 100, 50)  # image area, a different colour per still
        img[0:8] = 250  # burned-in header
        ds.set_pixel_data(img, "RGB", 8)
        ds.InstanceNumber = n + 1
        add_us_regions(ds, [(10, 12, 69, 51)])
        ds.save_as(tmp_path / f"{n}.dcm", enforce_file_format=True)
    other = base_dataset(UltrasoundImageStorage, "US", series_uid)  # different layout: kept apart
    other.set_pixel_data(np.full((60, 80, 3), 90, np.uint8), "RGB", 8)
    add_us_regions(other, [(0, 0, 79, 59)])
    other.save_as(tmp_path / "other.dcm", enforce_file_format=True)

    series, _ = load([tmp_path])
    assert sorted(s.num_frames for s in series) == [1, 4]
    stack = next(s for s in series if s.num_frames == 4)
    assert stack.is_color and stack.frames.shape == (4, 60, 80, 3) and stack.frames.dtype == np.uint8
    assert [int(stack.frames[i][30, 40, 0]) for i in range(4)] == [0, 40, 80, 120]  # instance order
    assert stack.mask_status == AVAILABLE
    assert render_frame(stack, 3, mask=True)[:8].max() == 0
    assert stack.kind == "stills"  # separate captures, not a clip
    from medconv.export import auto_formats

    assert auto_formats(stack) == ["png"]

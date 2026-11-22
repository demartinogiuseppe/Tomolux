from __future__ import annotations

import os

import numpy as np
import pydicom
import pytest
from imageio_ffmpeg import count_frames_and_secs
from PIL import Image

from medconv.anonymize import anonymize_file
from medconv.cli import main
from medconv.export import export_series
from medconv.loader import load
from medconv.render import apply_window, render_frame, resolve_window

from .conftest import PATIENT_ID, PATIENT_NAME


def test_ct_series_stacked_by_position_with_hu(ct_series):
    folder, expected_hu = ct_series
    series, _ = load([folder])
    assert len(series) == 1
    s = series[0]
    assert s.kind == "volume" and s.num_frames == 5
    # sorted by ImagePositionPatient, not InstanceNumber; rescale applied (HU)
    assert [float(f[5, 5]) for f in s.frames] == list(expected_hu)
    assert s.frames[0, 0, 0] == -1000
    assert s.default_window == (40.0, 400.0)


def test_ct_presets_and_custom_window(ct_series):
    folder, _ = ct_series
    s = load([folder])[0][0]
    assert resolve_window(s, "lung") == (-600, 1500)
    assert resolve_window(s, "10,20") == (10.0, 20.0)
    bone = render_frame(s, 4, resolve_window(s, "bone"))
    soft = render_frame(s, 4, resolve_window(s, "soft"))
    assert soft[5, 5] == 255  # 400 HU saturates a soft-tissue window
    assert 0 < bone[5, 5] < 255
    with pytest.raises(ValueError):
        resolve_window(s, "nonsense")


def test_window_function_bounds():
    vals = np.array([-1000.0, 40.0, 1000.0])
    out = apply_window(vals, 40, 400)
    assert out[0] == 0 and out[2] == 255 and 120 < out[1] < 135


def test_us_cine_to_mp4_keeps_frame_count_and_fps(us_cine, tmp_path):
    s = load([us_cine])[0][0]
    assert s.kind == "cine" and s.fps == pytest.approx(20.0)
    assert s.pixel_aspect == pytest.approx(2.0)
    paths = export_series(s, tmp_path / "out", ["auto"])
    assert [p.suffix for p in paths] == [".mp4"]
    nframes, secs = count_frames_and_secs(str(paths[0]))
    assert nframes == 12 and secs == pytest.approx(0.6, abs=0.06)


def test_aspect_correction_in_png(us_cine, tmp_path):
    s = load([us_cine])[0][0]
    png = export_series(s, tmp_path / "a", ["png"])[0]
    assert Image.open(png).size == (60, 80)  # 40 rows stretched x2
    png = export_series(s, tmp_path / "b", ["png"], fix_aspect=False)[0]
    assert Image.open(png).size == (60, 40)


def test_monochrome1_is_inverted(mono1, tmp_path):
    s = load([mono1])[0][0]
    assert s.invert
    img = render_frame(s, 0, resolve_window(s, "full"))
    assert img[0, 0] == 255 and img[0, 15] == 0
    img = render_frame(s, 0, resolve_window(s, "full"), invert=False)
    assert img[0, 0] == 0


def test_encapsulated_h264_video(h264_dicom, tmp_path):
    s = load([h264_dicom])[0][0]
    assert s.kind == "video" and s.frames is None
    mp4 = export_series(s, tmp_path / "v", ["mp4"])[0]
    nframes, _ = count_frames_and_secs(str(mp4))
    assert nframes == 25
    pngs = export_series(s, tmp_path / "p", ["png"])
    assert len(pngs) == 25
    assert Image.open(pngs[0]).size == (160, 120)
    assert Image.open(pngs[0]).mode == "RGB"


def test_gif_export(us_cine, tmp_path):
    s = load([us_cine])[0][0]
    gif = export_series(s, tmp_path, ["gif"], fix_aspect=False)[0]
    im = Image.open(gif)
    assert im.n_frames == 12 and im.info["duration"] == 50


def test_outputs_carry_no_patient_data(ct_series, tmp_path):
    folder, _ = ct_series
    out = tmp_path / "out"
    assert main(["convert", str(folder), "-o", str(out), "-f", "png", "-f", "mp4", "-f", "jpg"]) == 0
    files = [p for p in out.rglob("*") if p.is_file()]
    assert files
    for p in files:
        assert "Rossi" not in str(p) and PATIENT_ID not in str(p)
        data = p.read_bytes()
        for secret in (b"Rossi", PATIENT_ID.encode(), b"Ospedale"):
            assert secret not in data, (p, secret)


def test_anonymize_removes_identifiers_and_remaps_uids(ct_series, tmp_path):
    folder, _ = ct_series
    src = sorted(folder.glob("*.dcm"))[0]
    orig = pydicom.dcmread(src)
    dst = tmp_path / "anon" / "a1.dcm"
    anonymize_file(src, dst, salt="s")
    ds = pydicom.dcmread(dst)
    assert str(ds.PatientName) != PATIENT_NAME and ds.PatientID != PATIENT_ID
    assert "PatientBirthDate" not in ds and "InstitutionName" not in ds
    assert ds.StudyDate == ""
    assert ds.SeriesInstanceUID != orig.SeriesInstanceUID
    assert ds.file_meta.MediaStorageSOPInstanceUID == ds.SOPInstanceUID
    assert ds.SOPClassUID == orig.SOPClassUID
    assert np.array_equal(ds.pixel_array, orig.pixel_array)
    # same salt -> same mapping, so series stay together after anonymization
    other = sorted(folder.glob("*.dcm"))[1]
    anonymize_file(other, tmp_path / "anon" / "a2.dcm", salt="s")
    assert pydicom.dcmread(tmp_path / "anon" / "a2.dcm").SeriesInstanceUID == ds.SeriesInstanceUID
    # and the anonymized series still converts
    assert load([tmp_path / "anon"])[0][0].num_frames == 2


@pytest.mark.parametrize(
    "name,color",
    [
        ("CT_small.dcm", False),
        ("MR_small_RLE.dcm", False),
        ("MR_small_jpeg_ls_lossless.dcm", False),
        ("JPEG2000.dcm", False),
        ("examples_palette.dcm", True),
        ("examples_ybr_color.dcm", True),
        ("SC_rgb_rle_16bit.dcm", True),
        ("SC_ybr_full_422_uncompressed.dcm", True),
        ("image_dfl.dcm", False),
    ],
)
def test_pydicom_samples_decode(pydicom_samples, tmp_path, name, color):
    s = load([pydicom_samples / name])[0][0]
    assert s.is_color == color
    paths = export_series(s, tmp_path, ["auto"])
    assert paths and all(p.stat().st_size > 0 for p in paths)


def test_ybr_converted_to_rgb(pydicom_samples):
    # SC_rgb test images have a pure red band at the top
    s = load([pydicom_samples / "SC_ybr_full_422_uncompressed.dcm"])[0][0]
    r, g, b = (int(v) for v in s.frames[0, 2, 50])
    assert r > 200 and g < 40 and b < 40


def test_info_and_bad_input(tmp_path, capsys, us_cine):
    (tmp_path / "notes.txt").write_text("hello")
    assert main(["info", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "[cine]" in out and "20.00" in out and "Rossi" not in out
    empty = tmp_path / "empty"
    empty.mkdir()
    assert main(["info", str(empty)]) == 1


def test_cli_anonymize_random_salt_and_temp_cleanup(ct_series, h264_dicom, tmp_path):
    folder, _ = ct_series
    assert main(["anonymize", str(folder), "-o", str(tmp_path / "a1")]) == 0
    assert main(["anonymize", str(folder), "-o", str(tmp_path / "a2")]) == 0
    u1 = pydicom.dcmread(next((tmp_path / "a1").glob("*.dcm"))).SeriesInstanceUID
    u2 = pydicom.dcmread(next((tmp_path / "a2").glob("*.dcm"))).SeriesInstanceUID
    assert u1 != u2  # different random salt per run
    # extracted video bitstreams live in a private temp dir removed by cleanup()
    from medconv import tempfiles

    s = load([h264_dicom])[0][0]
    tmpdir = s.video_file.parent
    assert tmpdir.exists()
    if os.name == "posix":
        assert (tmpdir.stat().st_mode & 0o077) == 0  # private to the user
    tempfiles.cleanup()
    assert not tmpdir.exists()


def test_single_image_skips_video_formats(mono1, tmp_path):
    """A one-frame video is useless: video formats are dropped for single images."""
    from medconv.export import plan_export
    from medconv.loader import load

    series, _ = load([mono1])
    plan = plan_export(series[0], ["png", "mp4", "gif"])
    assert plan.formats == ["png"] and any("video formats skipped" in n for n in plan.notes)
    assert plan_export(series[0], ["mp4"]).formats == ["png"]
    assert plan_export(series[0], ["mkv"], depth="float").formats == ["tiff"]


def test_small_images_are_enlarged_by_default(tmp_path):
    """PET/NM-sized images are enlarged by the CLI; --scale 1 and exact depths keep them as they are."""
    from pydicom.uid import generate_uid

    from medconv.cli import main
    from medconv.export import auto_scale
    from medconv.loader import load

    from .conftest import base_dataset

    ds = base_dataset("1.2.840.10008.5.1.4.1.1.20", "NM", generate_uid())
    ds.set_pixel_data(np.arange(3 * 128 * 128, dtype=np.uint16).reshape(3, 128, 128), "MONOCHROME2", 16)
    ds.save_as(tmp_path / "nm.dcm", enforce_file_format=True)
    s = load([tmp_path / "nm.dcm"])[0][0]
    assert auto_scale(s) == 4.0 and auto_scale(s, "full") == 1.0
    for args, size in ((["-f", "png"], 512), (["-f", "png", "--scale", "1"], 128), (["-f", "png", "-d", "full"], 128)):
        out = tmp_path / f"o{len(args)}{size}"
        assert main(["convert", str(tmp_path / "nm.dcm"), "-o", str(out), *args]) == 0
        assert Image.open(next(out.rglob("*.png"))).size == (size, size)


def test_teaching_profile_makes_videos_only_of_clips_and_volumes(ct_series, mono1, tmp_path):
    from medconv.cli import main

    folder, _ = ct_series
    out = tmp_path / "t"
    assert main(["convert", str(folder), str(mono1), "-o", str(out), "--profile", "teaching"]) == 0
    videos = sorted(p.name.split("_")[0] for p in out.rglob("*.mp4"))
    assert videos == ["CT"]  # the single CR image gets a PNG only
    assert any(p.name.startswith("CR") for p in out.rglob("*.png"))


def test_auto_scale_uses_the_displayed_size():
    from medconv.export import auto_scale
    from medconv.model import Series

    frames = np.zeros((2, 307, 128), np.float32)  # coronal PET: 307 thin slices x 128 pixels
    s = Series(label="pt", modality="PT", kind="volume", frames=frames, pixel_aspect=2.5 / 5.3)
    assert auto_scale(s) == 4.0  # shown as 145 x 128
    assert auto_scale(s, fix_aspect=False) == 1.0  # 307 pixels without the correction


def test_cli_states_terms(capsys):
    from medconv.cli import main

    assert main(["terms"]) == 0
    out = capsys.readouterr().out
    assert "not a medical device" in out and "as is" in out and "no liability" in out
    with pytest.raises(SystemExit):
        main(["--version"])
    assert "Not a medical device" in capsys.readouterr().out

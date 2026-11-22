"""Regression tests for malicious-input handling (see docs/SECURITY.md)."""

from __future__ import annotations

import subprocess

import numpy as np
import pytest
from pydicom.uid import CTImageStorage

from medconv.cli import main
from medconv.export import export_series
from medconv.loader import load
from medconv.security import UnsafeReference, contained_file, output_path, printable, safe_name
from medconv.video import ffmpeg_exe

from .conftest import base_dataset

SECRET = b"TOP-SECRET-0123456789abcdef"


@pytest.fixture
def secret(tmp_path):
    p = tmp_path / "private" / "secret.txt"
    p.parent.mkdir()
    p.write_bytes(SECRET * 4)
    return p


def test_dicom_strings_cannot_escape_output_dir(tmp_path):
    ds = base_dataset(CTImageStorage, "CT")
    ds.Modality = "../../../PWNED"
    ds.set_pixel_data(np.zeros((8, 8), np.uint8), "MONOCHROME2", 8)
    src = tmp_path / "in" / "evil.dcm"
    src.parent.mkdir()
    ds.save_as(src, enforce_file_format=True)
    out = tmp_path / "a" / "b" / "out"
    assert main(["convert", str(src), "-o", str(out)]) == 0
    written = [p for p in tmp_path.rglob("*.png")]
    assert written and all(p.is_relative_to(out) for p in written)
    assert all(".." not in p.name and "/" not in p.name for p in written)


def test_safe_name_and_output_path(tmp_path):
    assert safe_name("../../etc/passwd") == "etc_passwd"
    assert safe_name("a\x1b[31mb") == "a_31mb"
    assert safe_name("....") == "series"
    with pytest.raises(ValueError):
        output_path(tmp_path, "../x.png")
    with pytest.raises(ValueError):
        output_path(tmp_path, "sub/../../x.png")


def test_export_rejects_unsafe_label_even_if_set_directly(us_cine, tmp_path):
    s = load([us_cine])[0][0]
    s.label = "../../escape"
    paths = export_series(s, tmp_path / "out", ["png"])
    assert all(p.is_relative_to(tmp_path / "out") for p in paths)


def test_interfile_cannot_read_files_outside_its_folder(tmp_path, secret):
    hdr = tmp_path / "scan" / "a.hv"
    hdr.parent.mkdir()
    for ref in (str(secret), "../private/secret.txt", "/dev/zero"):
        hdr.write_text(
            f"!INTERFILE :=\n!name of data file := {ref}\n!matrix size [1] := 4\n"
            "!matrix size [2] := 4\n!number of bytes per pixel := 1\n"
        )
        series, _ = load([hdr.parent])
        assert series == [], ref


def test_interfile_symlink_out_of_folder_is_rejected(tmp_path, secret):
    scan = tmp_path / "scan"
    scan.mkdir()
    try:
        (scan / "data.i33").symlink_to(secret)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks need extra privileges on this system")
    (scan / "a.hv").write_text(
        "!INTERFILE :=\n!name of data file := data.i33\n!matrix size [1] := 4\n"
        "!matrix size [2] := 4\n!number of bytes per pixel := 1\n"
    )
    assert load([scan])[0] == []


@pytest.mark.parametrize(
    "name,header",
    [
        ("b.mhd", "ObjectType = Image\nNDims = 2\nDimSize = 4 4\nElementType = MET_UCHAR\nElementDataFile = {ref}\n"),
        ("c.mha", "ObjectType = Image\nNDims = 2\nDimSize = 4 4\nElementType = MET_UCHAR\nElementDataFile = {ref}\n"),
        ("d.nhdr", "NRRD0004\ntype: uchar\ndimension: 2\nsizes: 4 4\nencoding: raw\ndata file: {ref}\n"),
        (
            "e.mhd",
            "ObjectType = Image\nNDims = 2\nDimSize = 4 4\nElementType = MET_UCHAR\nElementDataFile = LIST\n{ref}\n",
        ),
    ],
)
def test_itk_headers_cannot_reference_outside_files(tmp_path, secret, name, header):
    scan = tmp_path / "scan"
    scan.mkdir()
    for ref in (str(secret), "../private/secret.txt"):
        (scan / name).write_text(header.format(ref=ref))
        assert load([scan])[0] == [], (name, ref)


def test_itk_header_with_local_data_file_still_works(tmp_path):
    (tmp_path / "v.raw").write_bytes(bytes(range(16)))
    (tmp_path / "v.mhd").write_text(
        "ObjectType = Image\nNDims = 2\nDimSize = 4 4\nElementType = MET_UCHAR\nElementDataFile = v.raw\n"
    )
    s = load([tmp_path])[0][0]
    assert s.frames.shape == (1, 4, 4) and s.frames[0, 3, 3] == 15


def test_contained_file_rules(tmp_path, secret):
    scan = tmp_path / "scan"
    (scan / "sub").mkdir(parents=True)
    hdr = scan / "h.hdr"
    hdr.write_text("x")
    (scan / "ok.img").write_bytes(b"1")
    assert contained_file(hdr, "ok.img") == (scan / "ok.img").resolve()
    for bad in (str(secret), "../private/secret.txt", "/etc/passwd", "", "sub", "sub/../../x"):
        with pytest.raises(UnsafeReference):
            contained_file(hdr, bad)


def test_ffmpeg_refuses_playlists_and_concat_disguised_as_video(tmp_path, secret):
    clip = tmp_path / "ok.avi"
    subprocess.run(
        [
            ffmpeg_exe(),
            "-y",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=32x32:rate=5:duration=1",
            "-c:v",
            "mjpeg",
            str(clip),
        ],
        check=True,
    )
    (tmp_path / "hls.ts").write_text(f"#EXTM3U\n#EXTINF:1.0,\nfile://{secret}\n#EXT-X-ENDLIST\n")
    (tmp_path / "cat.mp4").write_text("ffconcat version 1.0\nfile ok.avi\n")
    series, _ = load([tmp_path])
    assert [s.source_files[0].name for s in series] == ["ok.avi"]


def test_memory_limit(monkeypatch, us_cine):
    monkeypatch.setenv("MEDCONV_MAX_MEMORY_MB", "64")
    big = base_dataset(CTImageStorage, "CT")
    big.Rows = big.Columns = 65535
    big.NumberOfFrames = 1000
    big.SamplesPerPixel, big.BitsAllocated, big.BitsStored, big.HighBit = 1, 16, 16, 15
    big.PixelRepresentation, big.PhotometricInterpretation = 0, "MONOCHROME2"
    big.PixelData = b"\0" * 16
    from medconv.dicom import decode_dataset

    with pytest.raises(MemoryError):
        decode_dataset(big)


def test_printable_strips_terminal_escapes():
    assert printable("ok\x1b]0;pwned\x07name") == "ok?]0;pwned?name"
    assert printable("line1\nline2\ttab") == "line1\nline2\ttab"


def test_jpeg_header_is_checked_before_decoding(tmp_path):
    """A 12-bit JPEG whose header promises a huge image is rejected before it is decoded."""
    imagecodecs = pytest.importorskip("imagecodecs")
    import numpy as np
    import pydicom
    from pydicom.encaps import encapsulate
    from pydicom.uid import CTImageStorage, JPEGLosslessSV1

    from medconv.decoders import _libjpeg_turbo, jpeg_frame_size

    from .conftest import base_dataset

    img = (np.arange(32 * 40) % 4096).astype(np.uint16).reshape(32, 40)
    stream = bytearray(imagecodecs.jpeg8_encode(img, lossless=True, bitspersample=12))
    assert jpeg_frame_size(bytes(stream)) == (32, 40)
    sof = bytes(stream).index(b"\xff\xc3")
    stream[sof + 5 : sof + 9] = (60000).to_bytes(2, "big") + (60000).to_bytes(2, "big")  # 60000 x 60000
    ds = base_dataset(CTImageStorage, "CT", ts=JPEGLosslessSV1)
    ds.Rows, ds.Columns = 32, 40
    ds.SamplesPerPixel, ds.PhotometricInterpretation = 1, "MONOCHROME2"
    ds.BitsAllocated, ds.BitsStored, ds.HighBit, ds.PixelRepresentation = 16, 12, 11, 0
    ds.PixelData = encapsulate([bytes(stream)])
    ds["PixelData"].is_undefined_length = True
    ds.save_as(tmp_path / "big.dcm", enforce_file_format=True)
    with pytest.raises(ValueError, match="JPEG header says 60000x60000"):
        _libjpeg_turbo(pydicom.dcmread(tmp_path / "big.dcm"))
    with pytest.raises(ValueError):
        jpeg_frame_size(b"\xff\xd8\xff\xd9")

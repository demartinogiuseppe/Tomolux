from __future__ import annotations

import subprocess

import nibabel as nib
import numpy as np
import pytest
import SimpleITK as sitk
from imageio_ffmpeg import count_frames_and_secs
from PIL import Image

from medconv.cli import main
from medconv.export import export_series
from medconv.formats import parse_interfile_header
from medconv.loader import load
from medconv.reformat import available_planes, reformat
from medconv.video import ffmpeg_exe


def _marker_volume():
    """(x,y,z)=(20,16,10) RAS+ volume with markers at two opposite corners."""
    vol = np.zeros((20, 16, 10), np.float32)
    vol[0, 0, 0] = 100  # x min = patient LEFT, y min = posterior, z min = inferior
    vol[19, 15, 9] = 200  # patient right, anterior, superior
    return vol


def test_nifti_orientation_and_spacing(tmp_path):
    nib.save(nib.Nifti1Image(_marker_volume(), np.diag([0.8, 0.9, 2.5, 1.0])), tmp_path / "v.nii.gz")
    s = load([tmp_path / "v.nii.gz"])[0][0]
    assert s.kind == "volume" and s.frames.shape == (10, 16, 20)
    assert s.spacing == pytest.approx((2.5, 0.9, 0.8))
    # radiological view: slice 0 inferior, row 0 anterior, column 0 = patient right
    assert s.frames[0][-1, -1] == 100
    assert s.frames[9][0, 0] == 200


def test_nifti_4d_gives_volume_and_cine(tmp_path):
    data = np.random.default_rng(0).random((8, 8, 4, 6)).astype(np.float32)
    img = nib.Nifti1Image(data, np.eye(4))
    img.header.set_xyzt_units("mm", "sec")
    img.header["pixdim"][4] = 0.5
    nib.save(img, tmp_path / "f.nii")
    series = load([tmp_path / "f.nii"])[0]
    kinds = sorted(s.kind for s in series)
    assert kinds == ["cine", "volume"]
    cine = next(s for s in series if s.kind == "cine")
    assert cine.num_frames == 6 and cine.fps == pytest.approx(2.0)


@pytest.mark.parametrize("ext", [".nrrd", ".mha", ".mhd"])
def test_itk_formats(tmp_path, ext):
    arr = np.zeros((6, 12, 14), np.int16)  # z, y, x
    arr[5, 0, 0] = 1000
    img = sitk.GetImageFromArray(arr)
    img.SetSpacing((0.7, 0.7, 3.0))
    sitk.WriteImage(img, str(tmp_path / f"v{ext}"))
    series, other = load([tmp_path])
    assert len(series) == 1, (series, other)
    s = series[0]
    assert s.frames.shape == (6, 12, 14) and s.frames[5, 0, 0] == 1000
    assert s.spacing == pytest.approx((3.0, 0.7, 0.7))
    assert not other  # the .raw companion of .mhd is not reported as unknown


def test_interfile_dynamic(tmp_path):
    frames = (np.arange(5)[:, None, None] * 10 + np.zeros((5, 8, 6))).astype(">u2")
    (tmp_path / "dyn.i33").write_bytes(frames.tobytes())
    (tmp_path / "dyn.h33").write_text(
        "!INTERFILE :=\n"
        "!name of data file := dyn.i33\n"
        "!matrix size [1] := 6\n"
        "!matrix size [2] := 8\n"
        "!number format := unsigned integer\n"
        "!number of bytes per pixel := 2\n"
        "imagedata byte order := BIGENDIAN\n"
        "!total number of images := 5\n"
        "!type of data := Dynamic\n"
        "image duration (sec) := 0.25\n"
        "scaling factor (mm/pixel) [1] := 4.0\n"
        "scaling factor (mm/pixel) [2] := 4.0\n"
        "!END OF INTERFILE :=\n"
    )
    hdr = parse_interfile_header(tmp_path / "dyn.h33")
    assert hdr["matrix size [1]"] == "6"
    series, other = load([tmp_path])
    assert len(series) == 1 and not other
    s = series[0]
    assert s.modality == "NM" and s.kind == "cine" and s.fps == pytest.approx(4.0)
    assert [float(f[0, 0]) for f in s.frames] == [0, 10, 20, 30, 40]
    mp4 = export_series(s, tmp_path / "o", ["mp4"], scale=4)[0]
    assert count_frames_and_secs(str(mp4))[0] == 5


def test_plain_video_streams_to_png_and_mp4(tmp_path):
    src = tmp_path / "endo.avi"
    subprocess.run(
        [
            ffmpeg_exe(),
            "-y",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=96x64:rate=10:duration=2",
            "-c:v",
            "mjpeg",
            str(src),
        ],
        check=True,
    )
    s = load([src])[0][0]
    assert s.kind == "video" and s.fps == pytest.approx(10)
    out = export_series(s, tmp_path / "o", ["png", "mp4"])
    pngs = [p for p in out if p.suffix == ".png"]
    assert len(pngs) == 20 and Image.open(pngs[0]).size == (96, 64)
    mp4 = next(p for p in out if p.suffix == ".mp4")
    assert count_frames_and_secs(str(mp4))[0] == 20


def test_reformat_dicom_stack(ct_series, tmp_path):
    folder, _ = ct_series  # 5 slices of 32x48, spacing 2.5 / 0.5 / 0.5
    s = load([folder])[0][0]
    assert available_planes(s) == ["acquired", "axial", "coronal", "sagittal"]
    assert reformat(s, "axial") is s
    cor = reformat(s, "coronal")
    assert cor.frames.shape == (32, 5, 48)
    assert cor.pixel_aspect == pytest.approx(5.0)
    assert cor.frames[0][0, 5] == 400 and cor.frames[0][4, 5] == 0  # superior on top
    sag = reformat(s, "sagittal")
    assert sag.frames.shape == (48, 5, 32)
    img = export_series(cor, tmp_path / "c", ["png"])[16]
    assert Image.open(img).size == (48, 25)


def test_cli_planes(ct_series, tmp_path):
    folder, _ = ct_series
    out = tmp_path / "o"
    assert main(["convert", str(folder), "-o", str(out), "-f", "mp4", "-p", "acquired", "-p", "coronal"]) == 0
    names = sorted(p.stem for p in out.glob("*.mp4"))
    assert len(names) == 2 and names[1] == names[0] + "_cor"


def test_stack_window_is_the_most_common_one(tmp_path):
    """The first slice may carry an outlier window: the stack uses the one most slices have."""
    from pydicom.uid import MRImageStorage, generate_uid

    from medconv.loader import load

    from .conftest import base_dataset

    uid = generate_uid()
    for k in range(5):
        ds = base_dataset(MRImageStorage, "MR", uid)
        ds.set_pixel_data(np.full((8, 8), 100 * k, np.uint16), "MONOCHROME2", 12)
        ds.ImageOrientationPatient = [1, 0, 0, 0, 1, 0]
        ds.ImagePositionPatient = [0, 0, float(k)]
        ds.WindowCenter, ds.WindowWidth = (185, 440) if k == 0 else (600, 1273)
        ds.save_as(tmp_path / f"{k}.dcm", enforce_file_format=True)
    series, _ = load([tmp_path])
    assert series[0].default_window == (600.0, 1273.0)


def test_native_ybr_cine_is_converted_like_pydicom(tmp_path):
    """Uncompressed YBR_FULL cines are converted frame by frame, with pydicom's result."""
    import pydicom
    from pydicom.pixels import convert_color_space
    from pydicom.uid import UltrasoundMultiFrameImageStorage

    from medconv.decoders import pixel_array

    from .conftest import base_dataset

    rng = np.random.default_rng(1)
    rgb = rng.integers(0, 256, (5, 24, 32, 3), dtype=np.uint8)
    ds = base_dataset(UltrasoundMultiFrameImageStorage, "US")
    ds.set_pixel_data(convert_color_space(rgb, "RGB", "YBR_FULL"), "YBR_FULL", 8)
    ds.save_as(tmp_path / "ybr.dcm", enforce_file_format=True)
    ds = pydicom.dcmread(tmp_path / "ybr.dcm")
    assert np.array_equal(pixel_array(ds), ds.pixel_array)


@pytest.mark.parametrize("signed", [False, True])
def test_12_bit_and_lossless_jpeg_without_gpl_decoders(tmp_path, signed):
    """12-bit JPEG Extended and JPEG Lossless are decoded with libjpeg-turbo (imagecodecs)."""
    imagecodecs = pytest.importorskip("imagecodecs")
    import pydicom
    from pydicom.encaps import encapsulate
    from pydicom.uid import CTImageStorage, JPEGExtended12Bit, JPEGLosslessSV1

    from medconv.decoders import pixel_array

    from .conftest import base_dataset

    rng = np.random.default_rng(3)
    y, x = np.mgrid[0:64, 0:80]
    values = (600 * np.sin(x / 9) * np.cos(y / 7) + rng.normal(0, 20, (64, 80))).astype(np.int16)
    if not signed:
        values = (values + 1024).astype(np.uint16)
    stored = (values.astype(np.int32) & 0xFFF).astype(np.uint16)  # 12-bit two's complement
    for ts, kwargs, tolerance in (
        (JPEGLosslessSV1, {"lossless": True, "bitspersample": 12}, 0),
        (JPEGExtended12Bit, {"level": 95, "bitspersample": 12}, 40),
    ):
        ds = base_dataset(CTImageStorage, "CT", ts=ts)
        ds.Rows, ds.Columns = values.shape
        ds.SamplesPerPixel, ds.PhotometricInterpretation = 1, "MONOCHROME2"
        ds.BitsAllocated, ds.BitsStored, ds.HighBit = 16, 12, 11
        ds.PixelRepresentation = int(signed)
        ds.PixelData = encapsulate([imagecodecs.jpeg8_encode(stored, **kwargs)])
        ds["PixelData"].is_undefined_length = True
        path = tmp_path / f"{ts.name[:10]}.dcm"
        ds.save_as(path, enforce_file_format=True)
        out = pixel_array(pydicom.dcmread(path))
        assert out.dtype == (np.int16 if signed else np.uint16)
        assert int(np.abs(out.astype(np.int32) - values).max()) <= tolerance, ts.name

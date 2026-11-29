"""Volume file export (NIfTI, NRRD, MetaImage, Analyze, Interfile) and ECAT 7 input."""

from __future__ import annotations

from pathlib import Path

import nibabel as nib
import numpy as np
import pydicom
import pytest
import SimpleITK as sitk
from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.uid import CTImageStorage, ExplicitVRLittleEndian, generate_uid

from tomolux.cli import main
from tomolux.export import export_series
from tomolux.loader import load
from tomolux.model import Series
from tomolux.reformat import reformat
from tomolux.volume_export import VOLUME_FORMATS, storage_dtype

SECRET = "VOLUME^SECRET"
ALL = list(VOLUME_FORMATS)


def _oblique_ct(folder: Path, positions=None):
    """A rotated stack with a tilted slice step (as with gantry tilt); files in shuffled order."""
    folder.mkdir(parents=True, exist_ok=True)
    hu = np.random.default_rng(1).integers(-1000, 2000, (7, 20, 24)).astype(np.int16)
    a = np.deg2rad(20)
    r = np.array([np.cos(a), np.sin(a), 0.0])
    c = np.array([0.0, np.cos(0.3), -np.sin(0.3)])
    c -= r * np.dot(r, c)
    c /= np.linalg.norm(c)
    step = np.cross(r, c) * 2.5 + c * 0.4
    origin = np.array([-100.0, 50.0, 30.0])
    uid = generate_uid()
    for k in range(hu.shape[0]):
        meta = FileMetaDataset()
        meta.MediaStorageSOPClassUID, meta.MediaStorageSOPInstanceUID = CTImageStorage, generate_uid()
        meta.TransferSyntaxUID = ExplicitVRLittleEndian
        ds = Dataset()
        ds.file_meta = meta
        ds.SOPClassUID, ds.SOPInstanceUID = CTImageStorage, meta.MediaStorageSOPInstanceUID
        ds.StudyInstanceUID, ds.SeriesInstanceUID, ds.Modality = generate_uid(), uid, "CT"
        ds.PatientName, ds.PatientID, ds.StudyDescription = SECRET, "VOL-ID-42", "SECRET STUDY"
        ds.set_pixel_data((hu[k] + 1024).astype(np.uint16), "MONOCHROME2", 12)
        ds.RescaleSlope, ds.RescaleIntercept = 1, -1024
        ds.ImageOrientationPatient = [*r, *c]
        ds.ImagePositionPatient = list(positions[k] if positions is not None else origin + k * step)
        ds.PixelSpacing = [0.9, 0.7]
        ds.save_as(folder / f"{(k * 5) % 7}.dcm", enforce_file_format=True)

    def world(i, j, k):
        return origin + i * 0.7 * r + j * 0.9 * c + k * step

    return hu, world


@pytest.fixture
def oblique(tmp_path):
    hu, world = _oblique_ct(tmp_path / "in")
    return load([tmp_path / "in"])[0][0], hu, world


def test_dicom_geometry_is_recorded(oblique):
    s, _, world = oblique
    assert s.info["origin"] == pytest.approx(world(0, 0, 0))
    assert s.info["slice_vector"] == pytest.approx(world(0, 0, 1) - world(0, 0, 0))
    assert "uneven_slices" not in s.info


def test_every_format_keeps_values_and_geometry(oblique, tmp_path):
    s, hu, world = oblique
    out = tmp_path / "out"
    notes: list[str] = []
    written = export_series(s, out, ALL, notes=notes)
    assert {p.suffix for p in written} == {".gz", ".nrrd", ".mha", ".hdr", ".img", ".hv", ".v"}
    assert any("Analyze 7.5 keeps no position" in n for n in notes)

    img = nib.load(str(out / f"{s.label}.nii.gz"))
    assert img.get_data_dtype() == np.int16
    assert np.array_equal(np.asarray(img.dataobj).transpose(2, 1, 0), hu)
    ras = img.affine @ [3, 5, 4, 1]
    assert [-ras[0], -ras[1], ras[2]] == pytest.approx(world(3, 5, 4), abs=1e-4)
    assert int(img.header["sform_code"]) == 1 and int(img.header["qform_code"]) == 1
    for ext in ("nrrd", "mha"):
        im = sitk.ReadImage(str(out / f"{s.label}.{ext}"))
        assert np.array_equal(sitk.GetArrayFromImage(im), hu)
        assert im.TransformIndexToPhysicalPoint((3, 5, 4)) == pytest.approx(world(3, 5, 4), abs=1e-4)

    # every file opens again in tomolux with the same values and spacing
    back = load([out])[0]
    assert sorted(b.info["format"] for b in back) == ["Analyze", "Interfile", "MHA", "NIfTI", "NRRD"]
    for b in back:
        assert np.array_equal(np.asarray(b.frames), hu), b.info["format"]
        tilted = float(np.linalg.norm(world(0, 0, 1) - world(0, 0, 0)))  # distance between slice centres
        assert b.spacing == pytest.approx((tilted, 0.9, 0.7), rel=1e-4), b.info["format"]


def test_no_patient_data_in_volume_files(oblique, tmp_path):
    s, _, _ = oblique
    written = export_series(s, tmp_path / "out", ALL)
    for p in written:
        raw = p.read_bytes() if p.suffix != ".gz" else __import__("gzip").decompress(p.read_bytes())
        for word in (b"SECRET", b"VOL-ID-42"):
            assert word not in raw, p.name


def test_volume_formats_ignore_depth_and_mix_with_images(oblique, tmp_path):
    s, hu, _ = oblique
    written = export_series(s, tmp_path / "o", ["png", "nii"], depth="8")
    assert sum(p.suffix == ".png" for p in written) == hu.shape[0]
    nii = next(p for p in written if p.name.endswith(".nii.gz"))
    assert np.array_equal(np.asarray(nib.load(str(nii)).dataobj).transpose(2, 1, 0), hu)  # not windowed
    assert export_series(s, tmp_path / "f", ["nii"], depth="float")  # no "TIFF only" error


def test_uneven_or_repeated_positions_are_refused(tmp_path):
    pos = [np.array([0.0, 0.0, z]) for z in (0, 2, 4, 6, 0, 2, 4)]  # two volumes at the same places
    _oblique_ct(tmp_path / "in", positions=pos)
    s = load([tmp_path / "in"])[0][0]
    assert s.info.get("uneven_slices")
    notes: list[str] = []
    assert export_series(s, tmp_path / "out", ["nii"], notes=notes) == []
    assert any("not evenly spaced" in n for n in notes)


def test_colour_and_reformats_are_skipped(oblique, tmp_path):
    s, _, _ = oblique
    notes: list[str] = []
    assert export_series(reformat(s, "coronal"), tmp_path / "c", ["nii"], notes=notes) == []
    rgb = Series("RGB", "US", "image", np.zeros((1, 8, 8, 3), np.uint8), is_color=True)
    assert export_series(rgb, tmp_path / "rgb", ["nrrd"], notes=notes) == []
    assert any("acquired plane" in n for n in notes) and any("colour" in n for n in notes)


def test_cine_is_written_over_time(tmp_path):
    frames = np.random.default_rng(2).random((6, 10, 12)).astype(np.float32)
    s = Series("CINE", "US", "cine", frames, fps=4.0, spacing=(1.0, 0.5, 0.5))
    written = export_series(s, tmp_path, ["nii", "nrrd", "interfile"])
    img = nib.load(str(tmp_path / "CINE.nii.gz"))
    assert img.shape == (12, 10, 1, 6) and img.header.get_zooms()[3] == pytest.approx(0.25)
    assert np.allclose(np.asarray(img.dataobj)[:, :, 0, :].transpose(2, 1, 0), frames)
    assert sitk.ReadImage(str(tmp_path / "CINE.nrrd")).GetSize() == (12, 10, 1, 6)
    back = next(b for b in load([tmp_path / "CINE.hv"])[0])
    assert back.kind == "cine" and back.fps == pytest.approx(4.0, rel=1e-4)
    assert np.allclose(np.asarray(back.frames), frames)
    assert len(written) == 4


def test_manual_masks_are_applied(oblique, tmp_path):
    s, hu, _ = oblique
    s.hide_regions = [(0, 0, 5, 3)]
    export_series(s, tmp_path, ["nii"])
    data = np.asarray(nib.load(str(tmp_path / f"{s.label}.nii.gz")).dataobj).transpose(2, 1, 0)
    assert (data[:, 0:4, 0:6] == hu.min()).all()
    assert np.array_equal(data[:, 4:, 6:], hu[:, 4:, 6:])


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ([-1024.0, 3071.0], np.int16),
        ([0.0, 60000.0], np.uint16),
        ([-5.0, 70000.0], np.int32),
        ([0.5, 1.0], np.float32),
        ([0.0, np.nan], np.float32),
    ],
)
def test_storage_type(values, expected):
    assert storage_dtype(np.array(values, np.float32).reshape(1, 1, 2)) == expected


def test_analyze_has_no_unsigned_16_bit():
    assert storage_dtype(np.array([[[0.0, 60000.0]]], np.float32), allow_uint16=False) == np.int32


def test_cli_volume_format(oblique, tmp_path):
    s, hu, _ = oblique
    src = s.source_files[0].parent
    assert main(["convert", str(src), "-o", str(tmp_path / "cli"), "-f", "nii", "-f", "interfile"]) == 0
    names = sorted(p.name for p in (tmp_path / "cli").rglob("*") if p.is_file())
    assert any(n.endswith(".nii.gz") for n in names) and any(n.endswith(".hv") for n in names)


def test_nifti_input_geometry_survives_round_trip(tmp_path):
    affine = np.array([[-0.8, 0.1, 0, 30], [0.05, 0.9, 0, -20], [0, 0, 2.5, 7], [0, 0, 0, 1.0]])
    vol = np.random.default_rng(3).integers(0, 1000, (12, 10, 5)).astype(np.int16)
    nib.save(nib.Nifti1Image(vol, affine), tmp_path / "a.nii.gz")
    s = load([tmp_path / "a.nii.gz"])[0][0]
    export_series(s, tmp_path / "out", ["nii"])
    out = nib.load(str(next((tmp_path / "out").glob("*.nii.gz"))))
    src = nib.as_closest_canonical(nib.load(str(tmp_path / "a.nii.gz")))
    dst = nib.as_closest_canonical(out)
    assert np.array_equal(np.asarray(src.dataobj), np.asarray(dst.dataobj))
    assert np.allclose(src.affine, dst.affine, atol=1e-4)


def test_ecat7_input():
    sample = Path(nib.__file__).parent / "tests" / "data" / "tinypet.v"
    if not sample.is_file():
        pytest.skip("nibabel test data not installed")
    s = load([sample])[0][0]
    ref = np.asarray(nib.ecat.load(str(sample)).get_fdata(), np.float32)[..., 0]
    assert s.modality == "PT" and s.kind == "volume" and s.info["format"] == "ECAT7"
    assert np.array_equal(np.asarray(s.frames), ref.transpose(2, 1, 0))
    assert s.spacing == pytest.approx((3.125, 2.2024, 2.2024), rel=1e-3)
    assert "patient" not in " ".join(map(str, s.info))


def test_ecat_detection_needs_the_magic(tmp_path):
    raw = tmp_path / "data.v"  # an Interfile data file is not ECAT
    raw.write_bytes(b"\0" * 64)
    series, other = load([raw])
    assert series == [] and other == [raw]


def test_ecat_sinogram_refused(tmp_path):
    sample = Path(nib.__file__).parent / "tests" / "data" / "tinypet.v"
    if not sample.is_file():
        pytest.skip("nibabel test data not installed")
    data = bytearray(sample.read_bytes())
    hdr = nib.ecat.load(str(sample)).header
    offset = hdr.binaryblock.find(hdr["file_type"].tobytes(), 50)  # big-endian int16 field
    assert offset > 0
    data[offset : offset + 2] = (3).to_bytes(2, "big")  # attenuation
    bad = tmp_path / "atten.v"
    bad.write_bytes(bytes(data))
    with pytest.warns(UserWarning, match="not an image"):
        assert load([bad])[0] == []


def test_dicom_series_written_from_pydicom_positions_match(oblique, tmp_path):
    """The NIfTI voxel (0,0,k) is exactly the ImagePositionPatient of the k-th sorted file."""
    s, _, _ = oblique
    export_series(s, tmp_path, ["nii"])
    img = nib.load(str(tmp_path / f"{s.label}.nii.gz"))
    for f in s.source_files:
        ds = pydicom.dcmread(f, stop_before_pixels=True)
        k = s.source_files.index(f)
        p = img.affine @ [0, 0, k, 1]
        assert [-p[0], -p[1], p[2]] == pytest.approx([float(v) for v in ds.ImagePositionPatient], abs=1e-4)


def test_ecat_looping_matrix_list_is_refused(tmp_path):
    """A matrix list that points back to itself must not make the reader loop forever."""
    sample = Path(nib.__file__).parent / "tests" / "data" / "tinypet.v"
    if not sample.is_file():
        pytest.skip("nibabel test data not installed")
    data = bytearray(sample.read_bytes())
    endian = nib.ecat.EcatHeader.from_fileobj(open(sample, "rb")).endianness  # noqa: SIM115
    word = np.dtype(np.int32).newbyteorder(endian)
    data[512:528] = np.array([30, 3, 0, 1], word).tobytes()  # block 2 -> block 3
    data[1024:1040] = np.array([30, 3, 0, 1], word).tobytes()  # block 3 -> block 3, forever
    bad = tmp_path / "loop.v"
    bad.write_bytes(bytes(data))
    with pytest.warns(UserWarning, match="damaged ECAT matrix list"):
        assert load([bad])[0] == []


def test_stored_window_travels_in_nifti_and_analyze(oblique, tmp_path):
    """CT C 40 / W 400 becomes cal_min -160 / cal_max 240 and is the window again on reload."""
    s, _, _ = oblique
    s.default_window = (40.0, 400.0)
    export_series(s, tmp_path, ["nii", "analyze"])
    img = nib.load(str(tmp_path / f"{s.label}.nii.gz"))
    assert (float(img.header["cal_min"]), float(img.header["cal_max"])) == (-160.0, 240.0)
    for name in (f"{s.label}.nii.gz", f"{s.label}.hdr"):
        back = load([tmp_path / name])[0][0]
        assert back.default_window == pytest.approx((40.0, 400.0)), name


def test_no_stored_window_leaves_the_range_empty(oblique, tmp_path):
    s, _, _ = oblique
    s.default_window = None
    export_series(s, tmp_path, ["nii"])
    img = nib.load(str(tmp_path / f"{s.label}.nii.gz"))
    assert float(img.header["cal_min"]) == 0.0 == float(img.header["cal_max"])
    assert load([tmp_path / f"{s.label}.nii.gz"])[0][0].default_window is None


def test_foreign_nifti_display_range_is_used(tmp_path):
    img = nib.Nifti1Image(np.zeros((4, 4, 3), np.int16), np.eye(4))
    img.header["cal_min"], img.header["cal_max"] = 0, 80  # e.g. a brain window
    nib.save(img, tmp_path / "b.nii.gz")
    assert load([tmp_path / "b.nii.gz"])[0][0].default_window == pytest.approx((40.0, 80.0))

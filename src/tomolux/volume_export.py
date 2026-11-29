"""Volume file formats for research tools: NIfTI-1, NRRD, MetaImage, Analyze 7.5, Interfile 3.3.

Unlike the image and video formats, these hold the original values (Hounsfield units,
activity, ...) of the whole grid with its geometry, so that the volume can be opened in
research software (3D Slicer, ITK-SNAP, FSL, SPM, AMIDE, STIR, ...). No windowing, colour
map or resize is applied. The files carry no patient data: only the voxel grid, its
spacing, origin and orientation, and a note that they are not for diagnostic use.

Geometry follows DICOM's patient coordinate system (LPS, millimetres): voxel ``(i, j, k)``
(column, row, frame) lies at ``origin + i * col_spacing * row_dir + j * row_spacing *
col_dir + k * slice_vector``. NIfTI stores it as RAS; NRRD and MetaImage as LPS.
Analyze 7.5 and Interfile 3.3 have no place for orientation or origin: the voxels are
written in a standard order and only the spacing is kept.

The writers use nibabel (MIT), SimpleITK (Apache-2.0) and, for Interfile, the public
Interfile 3.3 specification; no code of other converters is used.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .i18n import tr
from .masking import mask_pixels
from .model import Series
from .security import output_path

# format name -> written files
VOLUME_FORMATS = {
    "nii": (".nii.gz",),
    "nrrd": (".nrrd",),
    "mha": (".mha",),
    "analyze": (".hdr", ".img"),
    "interfile": (".hv", ".v"),
}
VOLUME_FORMAT_NAMES = {
    "nii": "NIfTI",
    "nrrd": "NRRD",
    "mha": "MetaImage",
    "analyze": "Analyze 7.5",
    "interfile": "Interfile 3.3",
}
NOTE = "Tomolux research export, not for diagnostic use"
Window = tuple[float, float] | None  # (center, width) stored with the series, e.g. CT C 40 / W 400


def display_range(window: Window) -> tuple[float, float] | None:
    """The stored window as the (cal_min, cal_max) display range of NIfTI/Analyze headers."""
    if window is None or not window[1] > 0:
        return None
    center, width = (float(v) for v in window)
    return center - width / 2, center + width / 2


def _set_display_range(header, window: Window) -> None:
    rng = display_range(window)
    if rng is not None:
        header["cal_min"], header["cal_max"] = rng


@dataclass
class Geometry:
    """Voxel grid to patient (LPS, mm): 4x4 matrix and whether the orientation is known."""

    matrix: np.ndarray
    oriented: bool
    positioned: bool

    @property
    def spacing(self) -> tuple[float, float, float]:
        """Distance between neighbours along i (columns), j (rows), k (frames)."""
        return tuple(float(np.linalg.norm(self.matrix[:3, a])) for a in range(3))  # type: ignore[return-value]

    @property
    def directions(self) -> np.ndarray:
        """3x3, columns: unit vectors of i, j, k."""
        m = self.matrix[:3, :3]
        return m / np.where(np.linalg.norm(m, axis=0) > 0, np.linalg.norm(m, axis=0), 1.0)

    @property
    def ras(self) -> np.ndarray:
        return np.diag([-1.0, -1.0, 1.0, 1.0]) @ self.matrix


def geometry(series: Series) -> Geometry:
    """Voxel-to-patient matrix of a series in the acquired plane."""
    s_slice, s_row, s_col = series.spacing or (1.0, 1.0, 1.0)
    vec = series.info.get("orientation_vectors")
    oriented = isinstance(vec, (list, tuple)) and len(vec) == 6
    cosines = np.asarray(vec if oriented else [1, 0, 0, 0, 1, 0], dtype=np.float64)
    r, c = cosines[:3], cosines[3:]
    step = series.info.get("slice_vector")
    if isinstance(step, (list, tuple)) and len(step) == 3 and series.kind != "cine":
        k = np.asarray(step, dtype=np.float64)
    else:
        normal = np.cross(r, c)
        k = normal / (np.linalg.norm(normal) or 1.0) * (s_slice or 1.0)
    origin = series.info.get("origin")
    positioned = isinstance(origin, (list, tuple)) and len(origin) == 3
    m = np.eye(4)
    m[:3, 0], m[:3, 1], m[:3, 2] = r * s_col, c * s_row, k
    if positioned:
        m[:3, 3] = np.asarray(origin, dtype=np.float64)
    return Geometry(m, oriented, positioned)


def _values(series: Series, mask: bool) -> np.ndarray:
    """Original values (N, H, W) as float32, with burned-in text / manual masks blacked out."""
    frames = np.asarray(series.ensure_decoded(), dtype=np.float32)
    if mask and series.can_mask:
        fill = float(np.nanmin(frames)) if frames.size else 0.0
        frames = mask_pixels(frames, series.keep_regions, series.hide_regions, fill, multiframe=True)
    return frames


def storage_dtype(frames: np.ndarray, allow_uint16: bool = True) -> np.dtype:
    """Smallest exact type: int16 / uint16 / int32 for whole numbers in range, else float32."""
    if frames.size == 0:
        return np.dtype(np.int16)
    integral = all(
        bool(np.isfinite(f).all()) and bool(np.array_equal(f, np.round(f))) for f in frames
    )  # slice by slice: no full-size temporary
    if not integral:
        return np.dtype(np.float32)
    lo, hi = float(frames.min()), float(frames.max())
    if lo >= -32768 and hi <= 32767:
        return np.dtype(np.int16)
    if allow_uint16 and lo >= 0 and hi <= 65535:
        return np.dtype(np.uint16)
    if lo >= -(2**31) and hi <= 2**31 - 1 and max(abs(lo), abs(hi)) < 2**24:  # float32 held them exactly
        return np.dtype(np.int32)
    return np.dtype(np.float32)


def why_not(series: Series) -> str | None:
    """Reason a series cannot be written as a volume file, or None."""
    if series.is_color or series.kind == "video":
        return tr("{label}: colour images and videos are not written as volume files", label=series.label)
    if series.kind == "stills":
        return tr("{label}: separate captures are not a volume; not written as volume files", label=series.label)
    if series.info.get("uneven_slices") and series.kind == "volume":
        return tr(
            "{label}: slices are not evenly spaced along one line (several volumes, e.g. diffusion, "
            "or missing slices); not written as volume files",
            label=series.label,
        )
    if series.plane != "acquired":
        return tr("{label}: volume files are written once, from the acquired plane", label=series.label)
    return None


def write_volume(series: Series, outdir: Path, label: str, fmt: str, mask: bool, notes: list[str] | None) -> list[Path]:
    """Write ``series`` as ``fmt`` (a key of VOLUME_FORMATS); returns the written files."""
    reason = why_not(series)
    if reason:
        if notes is not None:
            notes.append(reason)
        return []
    frames = _values(series, mask)
    geo = geometry(series)
    if notes is not None:
        if not geo.oriented:
            notes.append(tr("{label}: orientation unknown; voxels written as stored", label=series.label))
        if fmt in ("analyze", "interfile"):
            notes.append(
                tr(
                    "{label}: {fmt} keeps no position or orientation; prefer NIfTI or NRRD",
                    label=series.label,
                    fmt="Analyze 7.5" if fmt == "analyze" else "Interfile 3.3",
                )
            )
    fps = (series.fps or 1.0) if series.kind == "cine" else None  # time frames: 4D
    writer = {"nii": _nifti, "nrrd": _itk, "mha": _itk, "analyze": _analyze, "interfile": _interfile}[fmt]
    return writer(frames, geo, outdir, label, fmt, fps, series.default_window)


# --------------------------------------------------------------------------- writers


def _grid(frames: np.ndarray, fps: float | None) -> np.ndarray:
    """(N, H, W) frames -> nibabel order: (x=i, y=j, z=k) or, for a cine loop, (x, y, 1, t)."""
    vol = frames.transpose(2, 1, 0)
    return vol[:, :, np.newaxis, :] if fps is not None else vol


def _nifti(
    frames, geo: Geometry, outdir: Path, label: str, fmt: str, fps: float | None, window: Window = None
) -> list[Path]:
    import nibabel as nib

    dtype = storage_dtype(frames)
    img = nib.Nifti1Image(_grid(frames, fps).astype(dtype), geo.ras)
    hdr = img.header
    code = 1 if geo.positioned else (2 if geo.oriented else 0)  # scanner / aligned / unknown
    img.set_qform(geo.ras, code=code)
    img.set_sform(geo.ras, code=code)
    hdr.set_xyzt_units("mm", "sec")
    if fps:
        zooms = list(hdr.get_zooms())
        zooms[3] = 1.0 / fps
        hdr.set_zooms(zooms)
    hdr["descrip"] = NOTE.encode()
    hdr["aux_file"] = b""
    _set_display_range(hdr, window)  # viewers that honour cal_min/cal_max open with the same contrast
    hdr["db_name"] = b""
    dst = output_path(outdir, f"{label}.nii.gz")
    nib.save(img, str(dst))
    return [dst]


def _itk(
    frames, geo: Geometry, outdir: Path, label: str, fmt: str, fps: float | None, window: Window = None
) -> list[Path]:
    import SimpleITK as sitk

    dtype = storage_dtype(frames)
    d = geo.directions
    if fps is not None:  # (t, 1, H, W): x, y, one slice, time
        # GetImageFromArray would read a 4D array as vector pixels: join 3D frames instead
        img = sitk.JoinSeries([sitk.GetImageFromArray(f[np.newaxis]) for f in frames.astype(dtype)])
        img.SetSpacing((*geo.spacing, 1.0 / fps))
        img.SetOrigin((*map(float, geo.matrix[:3, 3]), 0.0))
        d4 = np.eye(4)
        d4[:3, :3] = d
        img.SetDirection(tuple(float(v) for v in d4.ravel()))
    else:
        img = sitk.GetImageFromArray(frames.astype(dtype))
        img.SetSpacing(geo.spacing)
        img.SetOrigin(tuple(float(v) for v in geo.matrix[:3, 3]))
        img.SetDirection(tuple(float(v) for v in d.ravel()))  # row-major; columns are the axes
    dst = output_path(outdir, f"{label}.{fmt}")
    sitk.WriteImage(img, str(dst), useCompression=True)
    return [dst]


def _analyze(
    frames, geo: Geometry, outdir: Path, label: str, fmt: str, fps: float | None, window: Window = None
) -> list[Path]:
    """Analyze 7.5 has no orientation: axes are put in the order SPM/FSL assume (LAS)."""
    import nibabel as nib

    dtype = storage_dtype(frames, allow_uint16=False)  # Analyze 7.5 has no unsigned 16-bit type
    data = _grid(frames, fps)
    if geo.oriented and fps is None:
        canon = nib.as_closest_canonical(nib.Nifti1Image(data, geo.ras))  # RAS+
        data = np.asarray(canon.dataobj)[::-1]  # x towards patient left
        zooms = canon.header.get_zooms()[:3]
    else:
        zooms = geo.spacing
    img = nib.AnalyzeImage(np.ascontiguousarray(data).astype(dtype), None)
    z = list(img.header.get_zooms())
    z[:3] = [float(v) for v in zooms]
    if fps and len(z) > 3:
        z[3] = 1.0 / fps
    img.header.set_zooms(z)
    img.header["descrip"] = NOTE.encode()
    img.header["db_name"] = b""
    _set_display_range(img.header, window)
    dst = output_path(outdir, f"{label}.hdr")
    nib.save(img, str(dst))
    return [dst, dst.with_suffix(".img")]


_INTERFILE_TYPES = {
    np.dtype(np.int16): ("signed integer", 2, "<i2"),
    np.dtype(np.uint16): ("unsigned integer", 2, "<u2"),
    np.dtype(np.int32): ("signed integer", 4, "<i4"),
    np.dtype(np.float32): ("short float", 4, "<f4"),
}


def _interfile(
    frames, geo: Geometry, outdir: Path, label: str, fmt: str, fps: float | None, window: Window = None
) -> list[Path]:
    """Interfile 3.3 header (.hv) and raw little-endian data (.v), keys as in the public spec."""
    from . import __version__

    number_format, nbytes, code = _INTERFILE_TYPES[storage_dtype(frames)]
    n, rows, cols = frames.shape
    sx, sy, sz = geo.spacing
    data = output_path(outdir, f"{label}.v")
    header = output_path(outdir, f"{label}.hv")
    frames.astype(code).tofile(data)
    dynamic = fps is not None and fps > 0
    lines = [
        "!INTERFILE :=",
        "; " + NOTE,
        "!imaging modality := nucmed",
        "!originating system := tomolux",
        "!version of keys := 3.3",
        "!conversion program := tomolux",
        f"!program version := {__version__}",
        "!GENERAL DATA :=",
        "!data offset in bytes := 0",
        f"!name of data file := {data.name}",
        "!GENERAL IMAGE DATA :=",
        f"!type of data := {'Dynamic' if dynamic else 'Tomographic'}",
        f"!total number of images := {n}",
        "imagedata byte order := LITTLEENDIAN",
        f"!number format := {number_format}",
        f"!number of bytes per pixel := {nbytes}",
        f"!matrix size [1] := {cols}",
        f"!matrix size [2] := {rows}",
        f"scaling factor (mm/pixel) [1] := {sx:.6g}",
        f"scaling factor (mm/pixel) [2] := {sy:.6g}",
    ]
    if dynamic:
        lines += [
            "!DYNAMIC STUDY (general) :=",
            "!number of frame groups := 1",
            f"!number of images this frame group := {n}",
            f"!image duration (sec) := {1.0 / (fps or 1.0):.6g}",
        ]
    else:
        lines += [
            "!SPECT STUDY (general) :=",
            "!process status := Reconstructed",
            "!SPECT STUDY (reconstructed data) :=",
            f"!number of slices := {n}",
            f"scaling factor (mm/pixel) [3] := {sz:.6g}",
            f"slice thickness (pixels) := {sz / sx if sx else 1.0:.6g}",
        ]
    lines.append("!END OF INTERFILE :=")
    header.write_text("\r\n".join(lines) + "\r\n", encoding="ascii")
    return [header, data]

"""Non-DICOM inputs: NIfTI/Analyze, ITK formats (NRRD, MetaImage, MINC...), Interfile, plain video.

Volumes are reoriented so that every loader returns the same convention as DICOM
axial stacks: slice index increases towards the head, image rows go anterior to
posterior, and image columns go from patient right to patient left (radiological view).
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import numpy as np

from .model import Series

NIFTI_SUFFIXES = (".nii", ".nii.gz", ".mgz", ".mgh")  # nibabel also reads FreeSurfer MGH
ITK_SUFFIXES = (".nrrd", ".nhdr", ".mha", ".mhd", ".mnc", ".mnc2", ".gipl", ".gipl.gz")
INTERFILE_SUFFIXES = (".hv", ".h33", ".h00")
VIDEO_SUFFIXES = (".mp4", ".m4v", ".mov", ".avi", ".mkv", ".webm", ".wmv", ".mpg", ".mpeg", ".m2v", ".ts", ".h264", ".hevc")
# Raw data files that belong to a header file next to them.
COMPANION_SUFFIXES = (".img", ".img.gz", ".raw", ".zraw", ".i33", ".i00", ".a00", ".dat")


def full_suffix(path: Path) -> str:
    name = path.name.lower()
    for double in (".nii.gz", ".img.gz", ".gipl.gz"):
        if name.endswith(double):
            return double
    return path.suffix.lower()


def _hash(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()[:8]


def is_interfile(path: Path) -> bool:
    try:
        with open(path, "rb") as fh:
            return fh.read(64).lstrip().upper().startswith(b"!INTERFILE")
    except OSError:
        return False


def detect(path: Path) -> str | None:
    """Return the loader name for ``path``, or None if not a supported non-DICOM format."""
    suffix = full_suffix(path)
    if suffix in (".mgz", ".mgh"):
        return "mgh"
    if suffix in NIFTI_SUFFIXES:
        return "nifti"
    if suffix in INTERFILE_SUFFIXES or (suffix == ".hdr" and is_interfile(path)):
        return "interfile"
    if suffix == ".hdr":
        return "analyze"
    if suffix in ITK_SUFFIXES:
        return "itk"
    if suffix in VIDEO_SUFFIXES:
        return "video"
    return None


def is_companion(path: Path, all_files: set[Path]) -> bool:
    """True for raw data files whose header is also among the inputs."""
    if full_suffix(path) not in COMPANION_SUFFIXES:
        return False
    stem = path.name[: -len(full_suffix(path))]
    return any(path.with_name(stem + s) in all_files for s in (".hdr", ".mhd", ".nhdr", ".hv", ".h33", ".h00"))


def _volume_series(
    label: str,
    frames: np.ndarray,
    spacing: tuple[float, float, float],
    info: dict,
    source: Path,
    modality: str = "",
    fps: float | None = None,
    kind: str | None = None,
) -> Series:
    n = frames.shape[0]
    if kind is None:
        kind = "image" if n == 1 else "volume"
    _, row, col = spacing
    return Series(
        label=label,
        modality=modality,
        kind=kind,  # type: ignore[arg-type]
        frames=frames,
        is_color=frames.ndim == 4,
        fps=fps,
        pixel_aspect=(row / col) if row > 0 and col > 0 else 1.0,
        spacing=spacing,
        source_files=[source],
        info={"rows": frames.shape[1], "columns": frames.shape[2], "frames": n, **info},
    )


# --------------------------------------------------------------------------- NIfTI / Analyze


def load_nifti(path: Path, fmt: str = "NIfTI") -> list[Series]:
    import nibabel as nib

    img = nib.load(str(path))
    if img.get_data_dtype().names:  # structured RGB types
        raise ValueError(f"{path.name}: RGB {fmt} is not supported")
    try:
        img = nib.as_closest_canonical(img)  # RAS+
    except Exception:  # noqa: BLE001 - Analyze without orientation: keep voxel order
        pass
    data = np.asarray(img.dataobj, dtype=np.float32)
    slope, inter = img.header.get_slope_inter() if hasattr(img.header, "get_slope_inter") else (None, None)
    if slope not in (None, 0, 1) or inter not in (None, 0):
        data = data * (slope or 1) + (inter or 0)
    zooms = [float(z) for z in img.header.get_zooms()] + [1.0, 1.0, 1.0]
    while data.ndim < 3:
        data = data[..., np.newaxis]
    base = f"{fmt.upper()}_{_hash(str(path.resolve()))}"
    info = {"format": fmt, "dims": list(img.shape), "voxel_mm": zooms[:3]}

    def to_frames(vol: np.ndarray) -> np.ndarray:
        # (x,y,z) RAS -> (z, rows=anterior..posterior, cols=right..left)
        return np.ascontiguousarray(vol.transpose(2, 1, 0)[:, ::-1, ::-1])

    spacing = (zooms[2], zooms[1], zooms[0])
    if data.ndim == 3 or data.shape[3] == 1:
        return [_volume_series(base, to_frames(data[..., 0] if data.ndim == 4 else data), spacing, info, path)]

    # 4D: first time point as a volume + the middle slice over time as a cine loop.
    out = [_volume_series(base, to_frames(data[..., 0]), spacing, info, path)]
    tr = zooms[3] if len(img.shape) > 3 else 0
    try:
        t_unit = img.header.get_xyzt_units()[1]
    except Exception:  # noqa: BLE001 - Analyze/MGH headers have no units
        t_unit = "sec"
    tr *= {"msec": 1e-3, "usec": 1e-6}.get(t_unit, 1.0)
    if tr > 100:  # a common header mistake: milliseconds stored with "sec" units
        tr /= 1000.0
    fps = 1.0 / tr if tr and tr > 0 else None
    mid = data.shape[2] // 2
    cine = np.ascontiguousarray(data[:, :, mid, :].transpose(2, 1, 0)[:, ::-1, ::-1])
    out.append(_volume_series(f"{base}_t", cine, spacing, {**info, "note": f"slice {mid} over time"}, path,
                              fps=fps, kind="cine"))
    return out


# --------------------------------------------------------------------------- ITK formats


def load_itk(path: Path) -> list[Series]:
    import SimpleITK as sitk

    img = sitk.ReadImage(str(path))
    ncomp = img.GetNumberOfComponentsPerPixel()
    if img.GetDimension() == 4:
        img = img[:, :, :, 0]
    if img.GetDimension() == 3 and ncomp == 1:
        try:
            img = sitk.DICOMOrient(img, "LPS")  # i->L, j->P, k->S: radiological axial stacks
        except RuntimeError:
            pass
    arr = sitk.GetArrayFromImage(img)
    sp = list(img.GetSpacing()) + [1.0]
    if img.GetDimension() == 2:
        arr = arr[np.newaxis]
        spacing = (1.0, sp[1], sp[0])
    else:
        spacing = (sp[2], sp[1], sp[0])
    fmt = full_suffix(path).lstrip(".").upper().replace(".GZ", "")
    info = {"format": fmt, "dims": list(img.GetSize()), "voxel_mm": sp[:3]}
    label = f"{fmt}_{_hash(str(path.resolve()))}"
    if ncomp in (3, 4):
        arr = arr[..., :3]
        if arr.dtype != np.uint8:
            top = float(arr.max()) or 1.0
            arr = np.clip(arr / top * 255.0, 0, 255).astype(np.uint8)
        return [_volume_series(label, arr, spacing, info, path)]
    if ncomp != 1:
        raise ValueError(f"{path.name}: {ncomp}-component pixels are not supported")
    return [_volume_series(label, arr.astype(np.float32), spacing, info, path)]


# --------------------------------------------------------------------------- Interfile

_KEY = re.compile(r"^\s*!?\s*(.*?)\s*:=\s*(.*?)\s*$")


def parse_interfile_header(path: Path) -> dict[str, str]:
    hdr: dict[str, str] = {}
    for line in path.read_text(encoding="latin-1", errors="replace").splitlines():
        m = _KEY.match(line)
        if m:
            key = re.sub(r"\s+", " ", m.group(1).lower().lstrip("!").strip())
            hdr.setdefault(key, m.group(2))
    return hdr


def _hget(hdr: dict[str, str], *keys: str, default: str | None = None) -> str | None:
    for k in keys:
        if k in hdr and hdr[k] != "":
            return hdr[k]
    return default


def load_interfile(path: Path) -> list[Series]:
    hdr = parse_interfile_header(path)
    data_name = _hget(hdr, "name of data file")
    if not data_name:
        raise ValueError(f"{path.name}: Interfile header without 'name of data file'")
    data_path = (path.parent / data_name.strip()).resolve()
    if not data_path.exists():
        alt = path.parent / Path(data_name.replace("\\", "/")).name
        data_path = alt if alt.exists() else data_path
    if not data_path.exists():
        raise ValueError(f"{path.name}: data file '{data_name}' not found")

    cols = int(_hget(hdr, "matrix size [1]", "matrix size[1]", default="0"))
    rows = int(_hget(hdr, "matrix size [2]", "matrix size[2]", default="0"))
    nbytes = int(_hget(hdr, "number of bytes per pixel", default="2"))
    fmt = (_hget(hdr, "number format", default="unsigned integer") or "").lower()
    order = (_hget(hdr, "imagedata byte order", default="BIGENDIAN") or "").upper()
    offset = int(_hget(hdr, "data offset in bytes", default="0") or 0)
    if rows <= 0 or cols <= 0:
        raise ValueError(f"{path.name}: matrix size missing")

    if "float" in fmt:
        kind_char = "f"
        if "long" in fmt:
            nbytes = 8
    elif "signed" in fmt and "unsigned" not in fmt:
        kind_char = "i"
    else:
        kind_char = "u"
    dtype = np.dtype(f"{'<' if order.startswith('LITTLE') else '>'}{kind_char}{nbytes}")
    raw = np.fromfile(data_path, dtype=dtype, offset=offset)
    per = rows * cols
    declared = _hget(hdr, "total number of images", "number of images/energy window",
                     "number of images", "number of slices")
    n = int(declared) if declared and declared.strip().isdigit() else raw.size // per
    n = max(1, min(n, raw.size // per))
    frames = raw[: n * per].reshape(n, rows, cols).astype(np.float32)

    scale = _hget(hdr, "quantification units", "scale factor")  # optional calibration
    try:
        if scale and float(scale) not in (0.0, 1.0):
            frames *= float(scale)
    except ValueError:
        pass

    def mm(key: str) -> float:
        try:
            return float(_hget(hdr, key, default="0") or 0)
        except ValueError:
            return 0.0

    sx = mm("scaling factor (mm/pixel) [1]") or 1.0
    sy = mm("scaling factor (mm/pixel) [2]") or sx
    sz = mm("slice thickness (pixels)") * sx or mm("scaling factor (mm/pixel) [3]") or sx
    data_type = (_hget(hdr, "type of data", default="") or "").lower()
    duration = mm("image duration (sec)")
    fps = 1.0 / duration if duration > 0 else None
    if n == 1:
        kind = "image"
    elif "tomographic" in data_type or "reconstructed" in data_type or "pet" in data_type:
        kind = "volume"
    else:
        kind = "cine"  # dynamic, gated, static multi-view, whole body...
    info = {"format": "Interfile", "type_of_data": data_type or "unknown", "number_format": f"{fmt}, {nbytes} B"}
    return [_volume_series(f"NM_INTERFILE_{_hash(str(path.resolve()))}", frames, (sz, sy, sx), info, path,
                           modality="NM", fps=fps, kind=kind)]


# --------------------------------------------------------------------------- plain video


def load_video(path: Path) -> list[Series]:
    import imageio_ffmpeg

    reader = imageio_ffmpeg.read_frames(str(path), pix_fmt="rgb24")
    meta = next(reader)
    reader.close()
    w, h = meta["size"]
    fps = float(meta.get("fps") or 0) or None
    duration = float(meta.get("duration") or 0)
    est = int(round(duration * fps)) if fps and duration else 0
    return [
        Series(
            label=f"VIDEO_{_hash(str(path.resolve()))}",
            modality="",
            kind="video",
            frames=None,
            is_color=True,
            fps=fps,
            video_file=path,
            burned_in_risk=True,
            source_files=[path],
            info={"format": full_suffix(path).lstrip(".").upper(), "rows": h, "columns": w,
                  "frames": est, "duration_s": round(duration, 2), "codec": meta.get("codec", "")},
        )
    ]


LOADERS = {
    "nifti": load_nifti,
    "analyze": lambda p: load_nifti(p, "Analyze"),
    "mgh": lambda p: load_nifti(p, "MGH"),
    "itk": load_itk,
    "interfile": load_interfile,
    "video": load_video,
}

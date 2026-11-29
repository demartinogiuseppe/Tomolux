"""Non-DICOM inputs: NIfTI/Analyze, ITK formats (NRRD, MetaImage, GIPL), Interfile, ECAT 7, plain video.

Volumes are reoriented so that every loader returns the same convention as DICOM
axial stacks: slice index increases towards the head, image rows go anterior to
posterior, and image columns go from patient right to patient left (radiological view).
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

import numpy as np

from .i18n import N_
from .model import Series
from .security import FFMPEG_INPUT_PARAMS, UnsafeReference, check_size, contained_file

NIFTI_SUFFIXES = (".nii", ".nii.gz", ".mgz", ".mgh")  # nibabel also reads FreeSurfer MGH
# MINC is not accepted: MINC2 is HDF5, whose external-storage datasets can reference arbitrary files.
ITK_SUFFIXES = (".nrrd", ".nhdr", ".mha", ".mhd", ".gipl", ".gipl.gz")
INTERFILE_SUFFIXES = (".hv", ".h33", ".h00")
VIDEO_SUFFIXES = (
    ".mp4",
    ".m4v",
    ".mov",
    ".avi",
    ".mkv",
    ".webm",
    ".wmv",
    ".mpg",
    ".mpeg",
    ".m2v",
    ".ts",
    ".h264",
    ".hevc",
)
# Raw data files that belong to a header file next to them.
COMPANION_SUFFIXES = (".img", ".img.gz", ".raw", ".zraw", ".i33", ".i00", ".a00", ".dat", ".v")


def full_suffix(path: Path) -> str:
    name = path.name.lower()
    for double in (".nii.gz", ".img.gz", ".gipl.gz"):
        if name.endswith(double):
            return double
    return path.suffix.lower()


def _hash(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()[:8]


ECAT_SUFFIXES = (".v",)
# ECAT 7 main header file types holding images (2 image-16, 6 volume-8, 7 volume-16, 10 image-8)
ECAT_IMAGE_TYPES = {2, 6, 7, 10}


def is_ecat7(path: Path) -> bool:
    try:
        with open(path, "rb") as fh:
            return fh.read(7) == b"MATRIX7"
    except OSError:
        return False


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
    if suffix in ECAT_SUFFIXES and is_ecat7(path):
        return "ecat"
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


def _lps(v) -> list[float]:
    return [float(-v[0]), float(-v[1]), float(v[2])]


def _ras_geometry(affine: np.ndarray, shape) -> dict[str, object]:
    """Origin and direction cosines (LPS) of frames made by ``to_frames`` from a RAS+ volume.

    Frame columns run along -x, rows along -y and slices along +z of the voxel grid.
    """
    nx, ny = int(shape[0]), int(shape[1])
    ax, ay, az = affine[:3, 0], affine[:3, 1], affine[:3, 2]
    origin = affine @ np.array([nx - 1, ny - 1, 0, 1.0])
    unit = lambda v: v / (np.linalg.norm(v) or 1.0)  # noqa: E731
    return {
        "orientation_vectors": _lps(unit(-ax)) + _lps(unit(-ay)),
        "origin": _lps(origin[:3]),
        "slice_vector": _lps(az),
    }


def _header_window(header) -> tuple[float, float] | None:
    """Display range of NIfTI/Analyze headers (cal_min/cal_max) as a (center, width) window."""
    try:
        lo, hi = float(header["cal_min"]), float(header["cal_max"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (np.isfinite(lo) and np.isfinite(hi) and hi > lo):
        return None
    return (lo + hi) / 2, hi - lo


def load_nifti(path: Path, fmt: str = "NIfTI") -> list[Series]:
    import nibabel as nib

    img: Any = nib.load(str(path))  # nibabel image classes differ in what they expose
    if img.get_data_dtype().names:  # structured RGB types
        raise ValueError(f"{path.name}: RGB {fmt} is not supported")
    try:
        img = nib.as_closest_canonical(img)  # RAS+
        oriented = True
    except Exception:  # noqa: BLE001 - Analyze without orientation: keep voxel order
        oriented = False
    check_size(float(np.prod(img.shape)) * 4, f"{fmt} volume")
    data = np.asarray(img.dataobj, dtype=np.float32)
    slope, inter = img.header.get_slope_inter() if hasattr(img.header, "get_slope_inter") else (None, None)
    if slope not in (None, 0, 1) or inter not in (None, 0):
        data = data * (slope or 1) + (inter or 0)
    zooms = [float(z) for z in img.header.get_zooms()] + [1.0, 1.0, 1.0]
    while data.ndim < 3:
        data = data[..., np.newaxis]
    base = f"{fmt.upper()}_{_hash(str(path.resolve()))}"
    info: dict[str, object] = {"format": fmt, "dims": list(img.shape), "voxel_mm": zooms[:3]}
    if oriented:  # frames are radiological axial: columns -> patient left, rows -> posterior
        info.update(_ras_geometry(np.asarray(img.affine, float), (*img.shape, 1, 1)))

    def to_frames(vol: np.ndarray) -> np.ndarray:
        # (x,y,z) RAS -> (z, rows=anterior..posterior, cols=right..left)
        return np.ascontiguousarray(vol.transpose(2, 1, 0)[:, ::-1, ::-1])

    spacing = (zooms[2], zooms[1], zooms[0])
    window = _header_window(img.header)
    if data.ndim == 3 or data.shape[3] == 1:
        single = _volume_series(base, to_frames(data[..., 0] if data.ndim == 4 else data), spacing, info, path)
        single.default_window = window
        return [single]

    # 4D: first time point as a volume + the middle slice over time as a cine loop.
    out = [_volume_series(base, to_frames(data[..., 0]), spacing, info, path)]
    out[0].default_window = window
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
    out.append(
        _volume_series(
            f"{base}_t", cine, spacing, {**info, "note": f"slice {mid} over time"}, path, fps=fps, kind="cine"
        )
    )
    out[-1].default_window = window
    return out


# --------------------------------------------------------------------------- ITK formats


def load_itk(path: Path) -> list[Series]:
    import SimpleITK as sitk

    check_itk_header(path)
    reader = sitk.ImageFileReader()
    reader.SetFileName(str(path))
    reader.ReadImageInformation()
    check_size(float(np.prod(reader.GetSize())) * max(1, reader.GetNumberOfComponents()) * 4, "volume")
    img = reader.Execute()
    ncomp = img.GetNumberOfComponentsPerPixel()
    if img.GetDimension() == 4:
        img = img[:, :, :, 0]
    if img.GetDimension() == 3 and ncomp == 1:
        try:
            img = sitk.DICOMOrient(img, "LPS")  # i->L, j->P, k->S: radiological axial stacks
            oriented = True
        except RuntimeError:
            oriented = False
    else:
        oriented = False
    arr = sitk.GetArrayFromImage(img)
    sp = list(img.GetSpacing()) + [1.0]
    if img.GetDimension() == 2:
        arr = arr[np.newaxis]
        spacing = (1.0, sp[1], sp[0])
    else:
        spacing = (sp[2], sp[1], sp[0])
    fmt = full_suffix(path).lstrip(".").upper().replace(".GZ", "")
    info: dict[str, object] = {"format": fmt, "dims": list(img.GetSize()), "voxel_mm": sp[:3]}
    if oriented:
        d = np.asarray(img.GetDirection(), float).reshape(3, 3)  # columns: i, j, k directions
        info["orientation_vectors"] = [*map(float, d[:, 0]), *map(float, d[:, 1])]
        info["origin"] = [float(v) for v in img.GetOrigin()]
        info["slice_vector"] = [float(v) for v in d[:, 2] * sp[2]]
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


_DATAFILE_KEYS = re.compile(r"^\s*(ElementDataFile|data\s*file|datafile)\s*[:=]+\s*(.*?)\s*$", re.IGNORECASE)


def check_itk_header(path: Path) -> None:
    """Refuse MetaImage/NRRD headers whose data files lie outside the header's folder.

    ``.mhd``/``.mha`` (ElementDataFile) and ``.nhdr``/``.nrrd`` (data file) may name a
    separate file, a ``LIST`` of files or a printf-style pattern. Every concrete name
    must resolve inside the header's folder.
    """
    with open(path, "rb") as fh:
        head = fh.read(65536)
    lines = head.decode("latin-1", errors="replace").splitlines()
    for i, line in enumerate(lines):
        m = _DATAFILE_KEYS.match(line)
        if not m:
            continue
        value = m.group(2)
        word = value.split()[0].upper() if value.split() else ""
        if word == "LOCAL":
            return
        if word == "LIST":
            names = [ln.strip() for ln in lines[i + 1 :] if ln.strip()]
            if not names:
                raise UnsafeReference(f"{path.name}: empty data file list")
            for n in names:
                contained_file(path, n)
            return
        if "%" in value:  # pattern: "name%03d.raw min max step [dim]"
            prefix = value.split()[0].split("%", 1)[0].replace("\\", "/")
            base = path.parent.resolve()
            if Path(prefix).is_absolute() or not (base / (prefix or ".")).resolve().is_relative_to(base):
                raise UnsafeReference(
                    f"{path.name}: data file pattern {value.split()[0]!r} is outside the header's folder"
                )
            return
        contained_file(path, value)
        return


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
    try:
        data_path = contained_file(path, data_name)
    except UnsafeReference:
        # Many NM exports store a Windows path; accept it only if the file sits next to the header.
        data_path = contained_file(path, Path(data_name.replace("\\", "/")).name)

    cols = int(_hget(hdr, "matrix size [1]", "matrix size[1]") or "0")
    rows = int(_hget(hdr, "matrix size [2]", "matrix size[2]") or "0")
    nbytes = int(_hget(hdr, "number of bytes per pixel") or "2")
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
    check_size(data_path.stat().st_size / max(1, nbytes) * 4, "Interfile data")
    raw = np.fromfile(data_path, dtype=dtype, offset=offset)
    per = rows * cols
    declared = _hget(
        hdr, "total number of images", "number of images/energy window", "number of images", "number of slices"
    )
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
    return [
        _volume_series(
            f"NM_INTERFILE_{_hash(str(path.resolve()))}",
            frames,
            (sz, sy, sx),
            info,
            path,
            modality="NM",
            fps=fps,
            kind=kind,
        )
    ]


# --------------------------------------------------------------------------- ECAT 7


def check_ecat_mlist(path: Path) -> None:
    """Refuse ECAT matrix lists that loop or point outside the file.

    The list is a chain of 512-byte blocks starting at block 2; each block names the next
    one, and 2 (or less) ends the chain. nibabel follows the chain without a limit, so a
    file whose chain loops would make it read forever.
    """
    from nibabel import ecat

    with open(path, "rb") as fh:
        endian = ecat.EcatHeader.from_fileobj(fh).endianness
        nblocks = path.stat().st_size // 512
        block, seen = 2, set()
        while True:
            if block > nblocks or block in seen:
                raise ValueError(f"{path.name}: damaged ECAT matrix list")
            seen.add(block)
            fh.seek((block - 1) * 512)
            n_unused, nxt, _, n_rows = np.frombuffer(fh.read(16), dtype=np.dtype(np.int32).newbyteorder(endian))
            if n_unused + n_rows != 31 or nxt <= 2:  # the same end conditions as nibabel
                return
            block = int(nxt)


def load_ecat(path: Path) -> list[Series]:
    """ECAT 7 image files (CTI/Siemens PET). Only technical fields of the header are used.

    ECAT stores no patient orientation: frames keep the stored order (rows top to bottom)
    and no orientation letters are shown.
    """
    from nibabel import ecat

    check_ecat_mlist(path)
    img: Any = ecat.load(str(path))
    file_type = int(img.header["file_type"])
    if file_type not in ECAT_IMAGE_TYPES:
        raise ValueError(f"{path.name}: ECAT file type {file_type} is not an image (sinograms are not supported)")
    shape = tuple(int(v) for v in img.shape) + (1,) * (4 - len(img.shape))
    if float(np.prod(shape)) > path.stat().st_size:  # at least one byte per voxel is stored
        raise ValueError(f"{path.name}: ECAT header declares more voxels than the file holds")
    check_size(float(np.prod(shape)) * 4, "ECAT volume")
    data = np.asarray(img.get_fdata(dtype=np.float32), dtype=np.float32).reshape(shape)
    zooms = [abs(float(v)) for v in np.sqrt((np.asarray(img.affine, float)[:3, :3] ** 2).sum(axis=0))]
    spacing = (zooms[2] or 1.0, zooms[1] or 1.0, zooms[0] or 1.0)
    base = f"PT_ECAT_{_hash(str(path.resolve()))}"
    units = img.header["data_units"].tobytes().split(b"\0", 1)[0].decode("ascii", "replace").strip()
    info: dict[str, object] = {"format": "ECAT7", "dims": list(shape), "voxel_mm": zooms, "units": units or None}

    def frames_of(vol: np.ndarray) -> np.ndarray:  # (x, y, z) -> (z, rows=y, cols=x)
        return np.ascontiguousarray(vol.transpose(2, 1, 0))

    out = [_volume_series(base, frames_of(data[..., 0]), spacing, info, path, modality="PT")]
    if shape[3] > 1:  # dynamic study: the middle slice over time
        durations = [float(img.get_subheaders().subheaders[k]["frame_duration"]) for k in range(shape[3])]
        mean_ms = float(np.mean(durations)) if durations else 0.0
        mid = shape[2] // 2
        cine = np.ascontiguousarray(data[:, :, mid, :].transpose(2, 1, 0))
        out.append(
            _volume_series(
                f"{base}_t",
                cine,
                spacing,
                {**info, "note": f"slice {mid} over time"},
                path,
                modality="PT",
                fps=1000.0 / mean_ms if mean_ms > 0 else None,
                kind="cine",
            )
        )
    return out


# --------------------------------------------------------------------------- plain video


def load_video(path: Path) -> list[Series]:
    import imageio_ffmpeg

    reader = imageio_ffmpeg.read_frames(str(path), pix_fmt="rgb24", input_params=FFMPEG_INPUT_PARAMS)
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
            mask_status="unavailable",
            mask_reason=N_("plain video files carry no Ultrasound Regions"),
            source_files=[path],
            info={
                "format": full_suffix(path).lstrip(".").upper(),
                "rows": h,
                "columns": w,
                "frames": est,
                "duration_s": round(duration, 2),
                "codec": meta.get("codec", ""),
            },
        )
    ]


LOADERS = {
    "nifti": load_nifti,
    "analyze": lambda p: load_nifti(p, "Analyze"),
    "mgh": lambda p: load_nifti(p, "MGH"),
    "itk": load_itk,
    "interfile": load_interfile,
    "ecat": load_ecat,
    "video": load_video,
}

"""DICOM loading: single files, multi-frame objects, slice series and encapsulated video."""

from __future__ import annotations

import hashlib
import warnings
from collections import Counter, defaultdict
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pydicom
from pydicom.dataset import Dataset
from pydicom.encaps import generate_fragments
from pydicom.errors import InvalidDicomError
from pydicom.multival import MultiValue
from pydicom.pixels import apply_color_lut, apply_modality_lut
from pydicom.uid import MPEGTransferSyntaxes

from . import masking
from .decoders import pixel_array
from .i18n import N_
from .lazy import LazyStack, lazy_threshold_bytes
from .masking import ultrasound_regions
from .model import Kind, Series
from .security import check_size, safe_name
from .tempfiles import private_tempdir

# Modalities that are normally acquired as time sequences.
CINE_MODALITIES = {"US", "IVUS", "XA", "RF", "ES", "GM", "XC", "OP", "IO"}

_VIDEO_EXT = {
    "1.2.840.10008.1.2.4.100": ".mpg",  # MPEG-2 MP@ML
    "1.2.840.10008.1.2.4.100.1": ".mpg",
    "1.2.840.10008.1.2.4.101": ".mpg",  # MPEG-2 MP@HL
    "1.2.840.10008.1.2.4.101.1": ".mpg",
    "1.2.840.10008.1.2.4.107": ".hevc",
    "1.2.840.10008.1.2.4.108": ".hevc",
}


def is_dicom(path: Path) -> bool:
    """Cheap check: DICM preamble, or a dataset pydicom can parse without it."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(132)
        if len(head) == 132 and head[128:132] == b"DICM":
            return True
        pydicom.dcmread(path, stop_before_pixels=True, force=False)
        return True
    except (InvalidDicomError, OSError, ValueError, TypeError, EOFError, AttributeError, KeyError):
        return False


def _int(ds: Dataset, key: str, default: int = 0) -> int:
    """Integer attribute, tolerant of malformed values."""
    try:
        return int(ds.get(key, default) or default)
    except (TypeError, ValueError):
        return default


def _short_hash(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()[:8]


def _label(ds: Dataset, fallback: str, suffix: str = "") -> str:
    """A non-identifying name: modality, series number and a hash of the series UID."""
    modality = str(ds.get("Modality", "OT") or "OT")
    number = ds.get("SeriesNumber")
    try:
        num = f"S{int(number):03d}"
    except (TypeError, ValueError):
        num = "S000"
    uid = str(ds.get("SeriesInstanceUID", "") or fallback)
    return f"{safe_name(modality, 'OT', 16)}_{num}_{_short_hash(uid + suffix)}"


def _first(value):
    if isinstance(value, (MultiValue, list, tuple)):
        return value[0] if len(value) else None
    return value


def _functional(ds: Dataset, seq_name: str, frame: int | None = None) -> Dataset | None:
    """Item of a functional group macro, per-frame first then shared."""
    if frame is not None and "PerFrameFunctionalGroupsSequence" in ds:
        pf = ds.PerFrameFunctionalGroupsSequence
        if frame < len(pf) and seq_name in pf[frame]:
            return pf[frame][seq_name][0]
    if "SharedFunctionalGroupsSequence" in ds:
        shared = ds.SharedFunctionalGroupsSequence[0]
        if seq_name in shared:
            return shared[seq_name][0]
    return None


def _default_window(ds: Dataset) -> tuple[float, float] | None:
    src = ds if "WindowCenter" in ds else _functional(ds, "FrameVOILUTSequence", 0)
    if src is None or "WindowCenter" not in src or "WindowWidth" not in src:
        return None
    try:
        center = float(_first(src.WindowCenter))
        width = float(_first(src.WindowWidth))
    except (TypeError, ValueError):
        return None
    return (center, width) if width > 0 else None


def _stack_window(headers: list[Dataset]) -> tuple[float, float] | None:
    """Window of a stack: the one most slices carry (the first slice may be an outlier)."""
    windows = [w for w in (_default_window(h) for h in headers) if w is not None]
    if not windows:
        return None
    return Counter(windows).most_common(1)[0][0]


def _fps(ds: Dataset) -> float | None:
    for key in ("RecommendedDisplayFrameRate", "CineRate"):
        val = ds.get(key)
        if val:
            try:
                fps = float(val)
                if fps > 0:
                    return fps
            except (TypeError, ValueError):
                pass
    ft = ds.get("FrameTime")
    if ft:
        try:
            ft = float(ft)
            if ft > 0:
                return 1000.0 / ft
        except (TypeError, ValueError):
            pass
    ftv = ds.get("FrameTimeVector")
    if ftv:
        vals = [float(v) for v in ftv[1:] if float(v) > 0]
        if vals:
            return 1000.0 / float(np.mean(vals))
    # Nuclear medicine dynamic studies: phase frame duration (ms).
    for item in ds.get("PhaseInformationSequence", []) or []:
        dur = item.get("ActualFrameDuration")
        if dur:
            return 1000.0 / float(dur)
    return None


def _pixel_spacing(ds: Dataset) -> tuple[float, float] | None:
    """(row, column) spacing in mm, if known."""
    spacing = ds.get("PixelSpacing") or ds.get("ImagerPixelSpacing")
    if spacing is None:
        measures = _functional(ds, "PixelMeasuresSequence", 0)
        if measures is not None:
            spacing = measures.get("PixelSpacing")
    if spacing is not None and len(spacing) == 2:
        try:
            row, col = float(spacing[0]), float(spacing[1])
            if row > 0 and col > 0:
                return row, col
        except (TypeError, ValueError):
            pass
    return _ultrasound_spacing(ds)


def _ultrasound_spacing(ds: Dataset) -> tuple[float, float] | None:
    """Physical calibration of a 2D ultrasound region (cm per pixel) as (row, col) mm."""
    for item in ds.get("SequenceOfUltrasoundRegions") or []:
        try:
            if int(item.get("RegionSpatialFormat", 0)) != 1:  # 1 = 2D tissue/flow image
                continue
            if int(item.PhysicalUnitsXDirection) != 3 or int(item.PhysicalUnitsYDirection) != 3:  # 3 = cm
                continue
            dx, dy = abs(float(item.PhysicalDeltaX)) * 10, abs(float(item.PhysicalDeltaY)) * 10
        except (AttributeError, TypeError, ValueError):
            continue
        if dx > 0 and dy > 0:
            return dy, dx
    return None


def _orientation_vectors(ds: Dataset) -> list[float] | None:
    """Row and column direction cosines (ImageOrientationPatient), LPS."""
    iop = ds.get("ImageOrientationPatient")
    if iop is None:
        item = _functional(ds, "PlaneOrientationSequence", 0)
        iop = item.get("ImageOrientationPatient") if item is not None else None
    try:
        values = [float(v) for v in iop] if iop is not None else []
    except (TypeError, ValueError):
        return None
    return values if len(values) == 6 else None


def _position(value) -> list[float] | None:
    try:
        v = [float(x) for x in value] if value is not None else []
    except (TypeError, ValueError):
        return None
    return v if len(v) == 3 and all(np.isfinite(v)) else None


def _frame_positions(ds: Dataset, n: int) -> list[list[float] | None]:
    """ImagePositionPatient of every frame of one file (enhanced multi-frame or classic)."""
    if "PerFrameFunctionalGroupsSequence" in ds:
        out = []
        for k in range(n):
            item = _functional(ds, "PlanePositionSequence", k)
            out.append(_position(item.get("ImagePositionPatient")) if item is not None else None)
        return out
    return [_position(ds.get("ImagePositionPatient"))] + [None] * (n - 1)


def geometry_info(positions: list[list[float] | None]) -> dict[str, object]:
    """Volume origin and slice step (LPS, mm) from the positions of frames in stored order.

    ``slice_vector`` is only given when the frames are evenly spaced along a line; a gantry
    tilt is kept (the step need not be perpendicular to the image plane). Otherwise
    ``uneven_slices`` is set: the frames are not one regular volume.
    """
    if not positions or positions[0] is None:
        return {}
    info: dict[str, object] = {"origin": positions[0]}
    if len(positions) < 2 or any(p is None for p in positions):
        return info
    pts = np.asarray(positions, float)
    step = (pts[-1] - pts[0]) / (len(pts) - 1)
    length = float(np.linalg.norm(step))
    expected = pts[0] + np.arange(len(pts))[:, None] * step
    if length >= 1e-4 and float(np.abs(pts - expected).max()) <= max(0.01, 0.05 * length):
        info["slice_vector"] = [float(v) for v in step]
    else:  # repeated positions (several volumes, e.g. diffusion) or uneven gaps
        info["uneven_slices"] = True
    return info


def _slice_spacing(ds: Dataset) -> float | None:
    for src in (ds, _functional(ds, "PixelMeasuresSequence", 0)):
        if src is None:
            continue
        for key in ("SpacingBetweenSlices", "SliceThickness"):
            try:
                v = float(src.get(key) or 0)
            except (TypeError, ValueError):
                v = 0
            if v > 0:
                return v
    return None


def _spacing(ds: Dataset, slice_spacing: float | None = None) -> tuple[float, float, float] | None:
    ps = _pixel_spacing(ds)
    if ps is None:
        return None
    return (slice_spacing or _slice_spacing(ds) or ps[1], ps[0], ps[1])


def _pixel_aspect(ds: Dataset) -> float:
    ps = _pixel_spacing(ds)
    if ps is not None:
        return ps[0] / ps[1]
    par = ds.get("PixelAspectRatio")
    if par is not None and len(par) == 2:
        try:
            v, h = float(par[0]), float(par[1])
            if v > 0 and h > 0:
                return v / h
        except (TypeError, ValueError):
            pass
    return 1.0


def _mask_fields(ds: Dataset) -> dict:
    """Burned-in text risk and, for ultrasound, the regions that hold the real image."""
    risk = _burned_in_risk(ds)
    regions, reason = ultrasound_regions(ds, _int(ds, "Rows", 0), _int(ds, "Columns", 0))
    if regions:
        status = masking.AVAILABLE
    elif risk:
        status = masking.UNAVAILABLE
        reason = reason if "SequenceOfUltrasoundRegions" in ds else N_("no Ultrasound Regions in the file")
    else:
        status, reason = masking.NOT_NEEDED, ""
    return {"burned_in_risk": risk, "keep_regions": regions, "mask_status": status, "mask_reason": reason}


def _burned_in_risk(ds: Dataset) -> bool:
    flag = str(ds.get("BurnedInAnnotation", "") or "").upper()
    if flag == "YES":
        return True
    if flag == "NO":
        return False
    return str(ds.get("Modality", "")) in CINE_MODALITIES | {"OT", "SC"}


def _rescale_frames(arr: np.ndarray, ds: Dataset) -> np.ndarray:
    """Apply the modality LUT / rescale, including enhanced multi-frame per-frame values."""
    if "ModalityLUTSequence" in ds:
        return np.asarray(apply_modality_lut(arr, ds), dtype=np.float32)
    if "RescaleSlope" in ds or "RescaleIntercept" in ds:
        # frame by frame: apply_modality_lut would build a float64 copy of the whole stack
        # (twice the final size); the per-frame float64 result is identical
        try:
            slope = float(ds.get("RescaleSlope", 1) or 1)
            intercept = float(ds.get("RescaleIntercept", 0) or 0)
        except (TypeError, ValueError):
            return np.asarray(apply_modality_lut(arr, ds), dtype=np.float32)
        frames = arr if arr.ndim == 3 else arr[np.newaxis]
        out = np.empty(frames.shape, np.float32)
        for i in range(frames.shape[0]):
            out[i] = frames[i] * slope + intercept
        return out if arr.ndim == 3 else out[0]
    out = arr.astype(np.float32)
    if "SharedFunctionalGroupsSequence" in ds or "PerFrameFunctionalGroupsSequence" in ds:
        for i in range(out.shape[0]):
            item = _functional(ds, "PixelValueTransformationSequence", i)
            if item is None:
                continue
            slope = float(item.get("RescaleSlope", 1) or 1)
            intercept = float(item.get("RescaleIntercept", 0) or 0)
            out[i] = out[i] * slope + intercept
    return out


def _to_uint8_rgb(arr: np.ndarray, bits: int) -> np.ndarray:
    if arr.dtype == np.uint8:
        return arr
    maxval = float((1 << bits) - 1) if bits else float(arr.max() or 1)
    return np.clip(arr.astype(np.float64) / maxval * 255.0 + 0.5, 0, 255).astype(np.uint8)


def decode_dataset(ds: Dataset) -> tuple[np.ndarray, bool]:
    """Return ``(frames, is_color)`` with frames shaped (N,H,W) or (N,H,W,3)."""
    nframes = _int(ds, "NumberOfFrames", 1)
    spp = _int(ds, "SamplesPerPixel", 1)
    photometric = str(ds.get("PhotometricInterpretation", "MONOCHROME2"))

    rows, cols = _int(ds, "Rows", 0), _int(ds, "Columns", 0)
    check_size(float(rows) * cols * max(nframes, 1) * max(spp, 1) * 4, "DICOM pixel data")
    arr = pixel_array(ds)  # YBR_* converted to RGB; GDCM isolated in a worker process
    if photometric == "PALETTE COLOR":
        arr = apply_color_lut(arr, ds)
        spp = 3

    if spp == 1:
        if arr.ndim == 2:
            arr = arr[np.newaxis]
        return _rescale_frames(arr, ds), False

    if arr.ndim == 3 and nframes == 1:
        arr = arr[np.newaxis]
    bits = _int(ds, "BitsStored", 8)
    if photometric == "PALETTE COLOR":
        # Palette LUT entries are 8 or 16 bit regardless of BitsStored.
        bits = 16 if arr.dtype != np.uint8 else 8
    return _to_uint8_rgb(arr, bits), True


def _extract_video(ds: Dataset, path: Path) -> Path:
    ts = str(ds.file_meta.TransferSyntaxUID)
    ext = _VIDEO_EXT.get(ts, ".h264")
    tmpdir = private_tempdir()
    out = tmpdir / f"{_short_hash(str(path))}{ext}"
    with open(out, "wb") as fh:
        for frag in generate_fragments(ds.PixelData):
            fh.write(frag)
    return out


def _summary(ds: Dataset) -> dict[str, object]:
    """Technical, non-identifying metadata only."""
    meta = getattr(ds, "file_meta", None)
    ts = meta.get("TransferSyntaxUID") if meta is not None else None
    return {
        "modality": str(ds.get("Modality", "")),
        "sop_class": getattr(ds.get("SOPClassUID"), "name", str(ds.get("SOPClassUID", ""))),
        "transfer_syntax": getattr(ts, "name", str(ts or "")),
        "rows": _int(ds, "Rows", 0),
        "columns": _int(ds, "Columns", 0),
        "frames": _int(ds, "NumberOfFrames", 1),
        "photometric": str(ds.get("PhotometricInterpretation", "")),
        "bits_stored": _int(ds, "BitsStored", 0),
        "pixel_spacing": [float(v) for v in ds.get("PixelSpacing", [])] or None,
        "manufacturer": str(ds.get("Manufacturer", "")),
        "series_description": str(ds.get("SeriesDescription", "")),
        "plane_axes": _plane_axes(ds),
        "orientation_vectors": _orientation_vectors(ds),
        "patient_orientation": [str(v) for v in ds.get("PatientOrientation", [])] or None,
        # grouping key only: a hash, never the UID itself
        "study": _short_hash(str(ds.get("StudyInstanceUID", ""))) if ds.get("StudyInstanceUID") else "",
        "study_description": str(ds.get("StudyDescription", "")),
    }


def _plane_axes(ds: Dataset) -> list[int] | None:
    """Dominant axis of column-index direction, row-index direction and slice normal."""
    iop = ds.get("ImageOrientationPatient")
    if iop is None:
        item = _functional(ds, "PlaneOrientationSequence", 0)
        iop = item.get("ImageOrientationPatient") if item is not None else None
    if iop is None or len(iop) != 6:
        return None
    try:
        r, c = np.array(iop[:3], float), np.array(iop[3:], float)
    except (TypeError, ValueError):
        return None
    axes = [int(np.argmax(np.abs(r))), int(np.argmax(np.abs(c))), int(np.argmax(np.abs(np.cross(r, c))))]
    return axes if len(set(axes)) == 3 else None


def load_dicom_file(path: Path) -> Series:
    """Load one DICOM file (single- or multi-frame, or encapsulated video)."""
    ds = pydicom.dcmread(path)
    if "PixelData" not in ds:
        raise ValueError(f"{path.name}: no pixel data (SOP class {ds.get('SOPClassUID', '?')})")
    modality = str(ds.get("Modality", "OT") or "OT")
    info = _summary(ds)
    base = dict(
        label=_label(ds, str(path), suffix=str(ds.get("SOPInstanceUID", ""))),
        modality=modality,
        fps=_fps(ds),
        default_window=_default_window(ds),
        invert=str(ds.get("PhotometricInterpretation", "")) == "MONOCHROME1",
        pixel_aspect=_pixel_aspect(ds),
        spacing=_spacing(ds),
        **_mask_fields(ds),
        source_files=[path],
        info=info,
    )

    ts = ds.file_meta.TransferSyntaxUID if "TransferSyntaxUID" in ds.file_meta else None
    if ts in MPEGTransferSyntaxes:
        return Series(kind="video", frames=None, is_color=True, video_file=_extract_video(ds, path), **base)

    frames, is_color = decode_dataset(ds)
    n = frames.shape[0]
    info.update(geometry_info(_frame_positions(ds, n)))
    kind: Kind
    if n == 1:
        kind = "image"
    elif base["fps"] is not None or modality in CINE_MODALITIES or modality == "NM":
        kind = "cine"
    else:
        kind = "volume"  # e.g. enhanced CT/MR, RT dose grids
    return Series(kind=kind, frames=frames, is_color=is_color, overlay_fn=_file_overlays(ds, n), **base)


def _slice_position(ds: Dataset) -> float | None:
    ipp, iop = ds.get("ImagePositionPatient"), ds.get("ImageOrientationPatient")
    if ipp is None or iop is None or len(ipp) != 3 or len(iop) != 6:
        return None
    row, col = np.array(iop[:3], float), np.array(iop[3:], float)
    return float(np.dot(np.cross(row, col), np.array(ipp, float)))


def _stack_key(ds: Dataset, path: Path):
    pos = _slice_position(ds)
    inst = ds.get("InstanceNumber")
    try:
        inst = int(inst)
    except (TypeError, ValueError):
        inst = 0
    return (0, pos, inst) if pos is not None else (1, inst, str(path))


def _mask_signature(ds: Dataset) -> tuple:
    """What decides the masking of an image: images that differ here are never stacked together.

    The masking of a stack is taken from its first image, so stills of one series with different
    screen layouts (ultrasound regions) or burned-in flags must stay in separate stacks, or text
    outside the first image's regions could be shown or exported.
    """
    regions = tuple(
        tuple(
            str(item.get(key))
            for key in ("RegionLocationMinX0", "RegionLocationMinY0", "RegionLocationMaxX1", "RegionLocationMaxY1")
        )
        for item in ds.get("SequenceOfUltrasoundRegions", [])
    )
    return regions, str(ds.get("BurnedInAnnotation", "") or "").upper()


Progress = Callable[[str, int, int], None]  # (stage, done, total)


def _overlay_groups(ds: Dataset) -> list[int]:
    """Groups 60xx that carry overlay bitmaps (OverlayData)."""
    return sorted(
        {
            e.tag.group
            for e in ds
            if 0x6000 <= e.tag.group <= 0x601E and e.tag.group % 2 == 0 and e.tag.element == 0x3000
        }
    )


def _overlay_planes(ds: Dataset) -> np.ndarray | None:
    """All overlay planes OR-ed together on the image grid: (H, W) or (N, H, W) bool."""
    groups = _overlay_groups(ds)
    if not groups:
        return None
    rows, cols = _int(ds, "Rows", 0), _int(ds, "Columns", 0)
    combined: np.ndarray | None = None
    for group in groups:
        try:
            arr = np.asarray(ds.overlay_array(group)).astype(bool)
        except Exception:  # noqa: BLE001 - a broken overlay is simply not shown
            continue
        origin = ds.get((group, 0x0050))
        try:
            r0, c0 = (int(origin.value[0]) - 1, int(origin.value[1]) - 1) if origin is not None else (0, 0)
        except (TypeError, ValueError, IndexError):
            r0, c0 = 0, 0
        shape = (arr.shape[0], rows, cols) if arr.ndim == 3 else (rows, cols)
        canvas = np.zeros(shape, bool)
        h, w = arr.shape[-2:]
        rs, cs = max(0, r0), max(0, c0)
        re_, ce = min(rows, r0 + h), min(cols, c0 + w)
        if re_ > rs and ce > cs:
            canvas[..., rs:re_, cs:ce] = arr[..., rs - r0 : re_ - r0, cs - c0 : ce - c0]
        if combined is None:
            combined = canvas
        elif combined.shape == canvas.shape:
            combined |= canvas
    return combined


def _file_overlays(ds: Dataset, nframes: int):
    planes = _overlay_planes(ds)
    if planes is None:
        return None

    def plane(index: int) -> np.ndarray | None:
        if planes.ndim == 2:
            return planes
        return planes[index] if index < planes.shape[0] else None

    return plane


def _stack_overlays(files: list[Path]):
    """Overlay of each slice file, read on demand (headers only) and cached."""
    cache: dict[int, np.ndarray | None] = {}

    def plane(index: int) -> np.ndarray | None:
        if index not in cache:
            if len(cache) > 64:
                cache.clear()
            try:
                planes = _overlay_planes(pydicom.dcmread(files[index], stop_before_pixels=True))
            except Exception:  # noqa: BLE001
                planes = None
            cache[index] = planes if planes is None or planes.ndim == 2 else planes[0]
        return cache[index]

    return plane


def _decode_slice(path: Path) -> np.ndarray:
    return decode_dataset(pydicom.dcmread(path))[0][0]


def load_series(paths: list[Path], progress: Progress | None = None) -> list[Series]:
    """Group DICOM files into series and load them.

    Single-frame images sharing SeriesInstanceUID and size are stacked into one
    volume (or cine, for time-based modalities); multi-frame files stay separate.
    Stacks above ``TOMOLUX_LAZY_MB`` are decoded lazily, slice by slice.
    """
    report = progress or (lambda stage, done, total: None)
    groups: dict[tuple, list[tuple[Path, Dataset]]] = defaultdict(list)
    singles: list[Path] = []
    total = len(paths)
    for n, p in enumerate(paths, 1):
        if n == 1 or n % 25 == 0 or n == total:
            report(N_("Reading headers"), n, total)
        try:
            hdr = pydicom.dcmread(p, stop_before_pixels=True)
        except Exception as exc:  # noqa: BLE001 - report and skip unreadable files
            warnings.warn(f"skipping {p.name}: {exc}", stacklevel=2)
            continue
        if "Rows" not in hdr:
            continue  # SR, KO, PR, ... without pixels
        ts = hdr.file_meta.get("TransferSyntaxUID") if hasattr(hdr, "file_meta") else None
        multi = _int(hdr, "NumberOfFrames", 1) > 1 or ts in MPEGTransferSyntaxes
        uid = hdr.get("SeriesInstanceUID")
        color = _int(hdr, "SamplesPerPixel", 1) != 1 or str(hdr.get("PhotometricInterpretation", "")) == "PALETTE COLOR"
        if multi or not uid:
            singles.append(p)
        else:
            groups[(str(uid), int(hdr.Rows), int(hdr.Columns), color, _mask_signature(hdr))].append((p, hdr))

    jobs = len(singles) + len(groups)
    done = 0
    result: list[Series] = []
    for p in singles:
        done += 1
        report(N_("Loading images"), done, jobs)
        try:
            result.append(load_dicom_file(p))
        except Exception as exc:  # noqa: BLE001
            warnings.warn(f"skipping {p.name}: {exc}", stacklevel=2)

    lazy_limit = lazy_threshold_bytes()
    for (uid, rows, cols, color, _sig), members in groups.items():
        done += 1
        report(N_("Loading images"), done, jobs)
        if len(members) == 1:
            try:
                result.append(load_dicom_file(members[0][0]))
            except Exception as exc:  # noqa: BLE001
                warnings.warn(f"skipping {members[0][0].name}: {exc}", stacklevel=2)
            continue
        members.sort(key=lambda m: _stack_key(m[1], m[0]))
        used: list[tuple[Path, Dataset]]
        frames: np.ndarray | LazyStack
        if color and float(len(members)) * rows * cols * 3 > lazy_limit:
            # colour stills are stacked in memory only: above the limit each stays a separate image
            for p, _ in members:
                try:
                    result.append(load_dicom_file(p))
                except Exception as exc:  # noqa: BLE001
                    warnings.warn(f"skipping {p.name}: {exc}", stacklevel=2)
            continue
        if not color and float(len(members)) * rows * cols * 4 > lazy_limit:
            used = members
            frames = LazyStack([p for p, _ in used], rows, cols, _decode_slice)
        else:
            decoded: list[np.ndarray] = []
            used = []
            for p, member_hdr in members:
                try:
                    decoded.append(_decode_slice(p))
                    used.append((p, member_hdr))
                except Exception as exc:  # noqa: BLE001
                    warnings.warn(f"skipping {p.name}: {exc}", stacklevel=2)
            if not decoded:
                continue
            if color:
                frames = np.empty((len(decoded), rows, cols, 3), np.uint8)
            else:
                frames = np.empty((len(decoded), rows, cols), np.float32)  # no extra copies
            for i, f in enumerate(decoded):
                frames[i] = f
            del decoded
        first = used[0][1]
        positions = [_slice_position(h) for _, h in used]
        gap = None
        if len(positions) > 1 and all(v is not None for v in positions):
            diffs = np.abs(np.diff(positions))
            diffs = diffs[diffs > 1e-4]
            gap = float(np.median(diffs)) if diffs.size else None
        modality = str(first.get("Modality", "OT") or "OT")
        fps = _fps(first)
        # Without a frame rate, a stack of colour or ultrasound/X-ray images is a set of
        # separate captures ("stills"), not a clip; reformatting needs grayscale volumes.
        kind: Kind
        if fps:
            kind = "cine"
        elif color or modality in CINE_MODALITIES:
            kind = "stills"
        else:
            kind = "volume"
        info = _summary(first)
        info["frames"] = len(used)
        info.update(geometry_info([_position(h.get("ImagePositionPatient")) for _, h in used]))
        result.append(
            Series(
                label=_label(first, uid),
                modality=modality,
                kind=kind,
                frames=frames,
                is_color=color,
                fps=fps,
                default_window=None if color else _stack_window([h for _, h in used]),
                invert=not color and str(first.get("PhotometricInterpretation", "")) == "MONOCHROME1",
                pixel_aspect=_pixel_aspect(first),
                spacing=_spacing(first, gap),
                **_mask_fields(first),
                source_files=[p for p, _ in used],
                overlay_fn=_stack_overlays([p for p, _ in used]) if _overlay_groups(first) else None,
                info=info,
            )
        )
    result.sort(key=lambda s: (str(s.info.get("study", "")), s.label, str(s.source_files[0]) if s.source_files else ""))
    _make_labels_unique(result)
    return result


def _make_labels_unique(series: list[Series]) -> None:
    seen: dict[str, int] = {}
    for s in series:
        n = seen.get(s.label, 0) + 1
        seen[s.label] = n
        if n > 1:
            s.label = f"{s.label}_{n}"

"""Turn modality values into 8-bit display pixels (windowing, inversion, aspect)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PIL import Image

from .colormaps import apply_colormap
from .lazy import frame_min_max, sample_frames
from .masking import mask_pixels
from .model import Series

# (center, width) in Hounsfield units; meaningful for CT only.
CT_PRESETS: dict[str, tuple[float, float]] = {
    "brain": (40, 80),
    "subdural": (75, 215),
    "stroke": (40, 40),
    "soft": (40, 400),
    "mediastinum": (50, 350),
    "liver": (60, 160),
    "lung": (-600, 1500),
    "bone": (400, 1800),
}

WINDOW_MODES = ("dicom", "auto", "full")


def auto_window(frames: np.ndarray, low: float = 0.5, high: float = 99.5) -> tuple[float, float]:
    """Percentile-based window over (a sample of) all frames, so video doesn't flicker."""
    flat = frames.reshape(-1)
    if flat.size > 4_000_000:
        flat = flat[:: flat.size // 4_000_000 + 1]
    lo, hi = np.percentile(flat, [low, high])
    if hi <= lo:
        lo, hi = float(flat.min()), float(flat.max())
    if hi <= lo:
        hi = lo + 1.0
    return (float(lo + hi) / 2.0, float(hi - lo))


def resolve_window(series: Series, spec: str | tuple[float, float] | None) -> tuple[float, float] | None:
    """Window for a grayscale series. ``spec``: preset name, mode, 'C,W' string or tuple."""
    if series.is_color:
        return None
    frames = series.ensure_decoded()
    if spec is None:
        spec = "dicom"
    if isinstance(spec, tuple):
        return float(spec[0]), float(spec[1])
    spec = spec.strip().lower()
    if spec in CT_PRESETS:
        return CT_PRESETS[spec]
    if spec == "dicom":
        return series.default_window or auto_window(sample_frames(frames))
    if spec == "auto":
        return auto_window(sample_frames(frames))
    if spec == "full":
        lo, hi = frame_min_max(frames)
        return ((lo + hi) / 2.0, max(hi - lo, 1.0))
    if "," in spec:
        c, w = spec.split(",", 1)
        return float(c), float(w)
    raise ValueError(f"unknown window '{spec}'; use {', '.join(WINDOW_MODES + tuple(CT_PRESETS))} or C,W")


def apply_window(values: np.ndarray, center: float, width: float, depth: int = 8) -> np.ndarray:
    """DICOM PS3.3 C.11.2.1.2 linear VOI function -> uint8 (depth 8) or uint16 (depth 16)."""
    top = 255.0 if depth == 8 else 65535.0
    width = max(width, 1.0)
    out = ((values - (center - 0.5)) / (width - 1.0 if width > 1 else 1.0) + 0.5) * top
    return np.clip(np.rint(out) if depth != 8 else out, 0, top).astype(np.uint8 if depth == 8 else np.uint16)


PROJECTIONS = ("none", "mip", "minip", "mean")


@dataclass(frozen=True)
class Slab:
    """Thick-slab projection around a slice: MIP, MinIP or average.

    ``thickness_mm`` None means the whole volume (a single projection image).
    """

    mode: str = "mip"
    thickness_mm: float | None = 10.0

    @staticmethod
    def parse(text: str) -> Slab:
        """'mip:10' (mm), 'minip:all', 'mean:5'."""
        mode, _, thick = text.partition(":")
        mode = mode.strip().lower()
        if mode not in PROJECTIONS[1:]:
            raise ValueError(f"projection must be one of {', '.join(PROJECTIONS[1:])}")
        if thick.strip().lower() in ("", "all"):
            return Slab(mode, None)
        value = float(thick)
        if value <= 0:
            raise ValueError("slab thickness must be positive")
        return Slab(mode, value)


def slab_range(series: Series, index: int, slab: Slab) -> tuple[int, int]:
    """[first, last] slice indices covered by ``slab`` around ``index``."""
    n = series.num_frames
    if slab.thickness_mm is None:
        return 0, n - 1
    step = series.spacing[0] if series.spacing and series.spacing[0] > 0 else 1.0
    count = max(1, int(round(slab.thickness_mm / step)))
    first = max(0, index - count // 2)
    return first, min(n - 1, first + count - 1)


def project(series: Series, index: int, slab: Slab) -> np.ndarray:
    frames = series.ensure_decoded()
    first, last = slab_range(series, index, slab)
    out = np.array(frames[first], dtype=np.float32)
    for i in range(first + 1, last + 1):  # one slice at a time: works for lazy stacks too
        f = frames[i]
        if slab.mode == "mip":
            np.maximum(out, f, out=out)
        elif slab.mode == "minip":
            np.minimum(out, f, out=out)
        else:
            out += f
    if slab.mode == "mean":
        out /= last - first + 1
    return out


def render_frame(
    series: Series,
    index: int,
    window: tuple[float, float] | None = None,
    invert: bool | None = None,
    depth: int = 8,
    mask: bool = False,
    colormap: str | None = None,
    slab: Slab | None = None,
    overlays: bool = False,
) -> np.ndarray:
    """One display frame: uint8 (depth 8) or uint16 (depth 16); colour frames are uint8 RGB.

    Order: projection (``slab``), window, inversion, ``colormap`` (8-bit only), DICOM
    ``overlays`` and finally ``mask`` (burned-in text), so masks always win.
    """
    frames = series.ensure_decoded()
    if series.is_color:
        img = frames[index]
    else:
        frame = project(series, index, slab) if slab is not None and slab.mode != "none" else frames[index]
        if window is None:
            window = resolve_window(series, None)
        assert window is not None  # grayscale series always get a window
        center, width = window
        img = apply_window(frame, center, width, depth=depth)
        if series.invert if invert is None else invert:
            img = np.iinfo(img.dtype).max - img
        if colormap and colormap != "gray" and depth == 8:
            img = apply_colormap(img, colormap)
    if overlays and series.overlay_fn is not None:
        plane = series.overlay_fn(index)
        if plane is not None and plane.shape == img.shape[:2]:
            img = img.copy()
            img[plane] = (255, 255, 0) if img.ndim == 3 else np.iinfo(img.dtype).max
    if mask and series.can_mask:
        img = mask_pixels(img, series.keep_regions, series.hide_regions, 0)
    return img


def full_range_encoding(series: Series) -> tuple[float, float]:
    """(slope, intercept) so that ``value = stored * slope + intercept`` fits uint16.

    Integer data whose range fits 16 bits is stored exactly (slope 1). Negative values
    (CT Hounsfield units) are shifted by the minimum, e.g. HU -1024 -> 0. Anything else
    (fractional rescale, PET, dose) is scaled linearly over 65535 levels.
    """
    frames = series.ensure_decoded()
    lo, hi = frame_min_max(frames)
    integer = all(bool(np.all(np.equal(np.mod(f, 1), 0))) for f in frames)  # one slice at a time
    if integer and hi - lo <= 65535:
        intercept = lo if lo < 0 or hi > 65535 else 0.0
        return 1.0, intercept
    return (max(hi - lo, 1e-12) / 65535.0), lo


def encode_full_range(frame: np.ndarray, slope: float, intercept: float) -> np.ndarray:
    return np.clip(np.rint((frame - intercept) / slope), 0, 65535).astype(np.uint16)


def to_pil(
    pixels: np.ndarray,
    pixel_aspect: float = 1.0,
    scale: float = 1.0,
    fix_aspect: bool = True,
) -> Image.Image:
    """PIL image with optional aspect correction (non-square pixels) and scaling.

    uint16 and float32 frames are resampled in floating point, so 16-bit precision is kept.
    """
    sx = scale
    sy = scale * (pixel_aspect if fix_aspect else 1.0)
    resize = abs(sx - 1.0) > 1e-3 or abs(sy - 1.0) > 1e-3
    if pixels.dtype in (np.uint16, np.float32) and pixels.ndim == 2:
        if not resize:
            return Image.fromarray(pixels)
        f = Image.fromarray(pixels.astype(np.float32), mode="F")
        f = f.resize((max(1, round(f.width * sx)), max(1, round(f.height * sy))), Image.Resampling.LANCZOS)
        arr = np.asarray(f)
        if pixels.dtype == np.uint16:
            arr = np.clip(np.rint(arr), 0, 65535).astype(np.uint16)
        return Image.fromarray(arr)
    img = Image.fromarray(pixels)
    if resize:
        w = max(1, round(img.width * sx))
        h = max(1, round(img.height * sy))
        resample = Image.Resampling.NEAREST if scale >= 2 and pixel_aspect == 1.0 else Image.Resampling.LANCZOS
        img = img.resize((w, h), resample)
    return img

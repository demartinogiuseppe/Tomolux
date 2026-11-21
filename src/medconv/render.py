"""Turn modality values into 8-bit display pixels (windowing, inversion, aspect)."""

from __future__ import annotations

import numpy as np
from PIL import Image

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
        return series.default_window or auto_window(frames)
    if spec == "auto":
        return auto_window(frames)
    if spec == "full":
        lo, hi = float(frames.min()), float(frames.max())
        return ((lo + hi) / 2.0, max(hi - lo, 1.0))
    if "," in spec:
        c, w = spec.split(",", 1)
        return float(c), float(w)
    raise ValueError(f"unknown window '{spec}'; use {', '.join(WINDOW_MODES + tuple(CT_PRESETS))} or C,W")


def apply_window(values: np.ndarray, center: float, width: float) -> np.ndarray:
    """DICOM PS3.3 C.11.2.1.2 linear VOI function, output 0..255 uint8."""
    width = max(width, 1.0)
    out = ((values - (center - 0.5)) / (width - 1.0 if width > 1 else 1.0) + 0.5) * 255.0
    return np.clip(out, 0, 255).astype(np.uint8)


def render_frame(
    series: Series,
    index: int,
    window: tuple[float, float] | None = None,
    invert: bool | None = None,
) -> np.ndarray:
    """One frame as uint8, (H,W) for grayscale or (H,W,3) for color."""
    frames = series.ensure_decoded()
    frame = frames[index]
    if series.is_color:
        return frame
    if window is None:
        window = resolve_window(series, None)
    img = apply_window(frame, *window)
    if series.invert if invert is None else invert:
        img = 255 - img
    return img


def to_pil(
    pixels: np.ndarray,
    pixel_aspect: float = 1.0,
    scale: float = 1.0,
    fix_aspect: bool = True,
) -> Image.Image:
    """PIL image with optional aspect correction (non-square pixels) and scaling."""
    img = Image.fromarray(pixels)
    sx = scale
    sy = scale * (pixel_aspect if fix_aspect else 1.0)
    if abs(sx - 1.0) > 1e-3 or abs(sy - 1.0) > 1e-3:
        w = max(1, round(img.width * sx))
        h = max(1, round(img.height * sy))
        resample = Image.Resampling.NEAREST if scale >= 2 and pixel_aspect == 1.0 else Image.Resampling.LANCZOS
        img = img.resize((w, h), resample)
    return img

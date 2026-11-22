"""Burned-in annotations for exported images: scale bar and orientation letters.

Orientation is derived from the patient-based direction cosines (DICOM LPS: +x left,
+y posterior, +z superior). The letters shown on each side of the image are those of
the direction the image axis points to, e.g. "L" on the right edge of a radiological
axial view. Oblique axes give two or three letters ("LA").
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .model import Series

# letter for the positive / negative direction of each LPS axis
_POS = ("L", "P", "S")
_NEG = ("R", "A", "I")
_OPPOSITE = {"L": "R", "R": "L", "A": "P", "P": "A", "S": "I", "I": "S", "H": "F", "F": "H"}


def direction_letters(vec) -> str:
    """'L', 'RA', 'SPL'… for a direction vector in LPS (largest components first)."""
    v = np.asarray(vec, float)
    if not np.any(v):
        return ""
    order = np.argsort(-np.abs(v))
    out = ""
    for axis in order:
        if abs(v[axis]) >= 0.25 or not out:
            out += _POS[axis] if v[axis] > 0 else _NEG[axis]
    return out


def orientation_labels(series: Series) -> dict[str, str] | None:
    """{'left', 'right', 'top', 'bottom'} letters, or None when the orientation is unknown."""
    vectors = series.info.get("orientation_vectors")
    if isinstance(vectors, (list, tuple)) and len(vectors) == 6:
        r, c = np.asarray(vectors[:3], float), np.asarray(vectors[3:], float)
        right, bottom = direction_letters(r), direction_letters(c)
        return {"right": right, "left": direction_letters(-r), "bottom": bottom, "top": direction_letters(-c)}
    po = series.info.get("patient_orientation")
    if isinstance(po, (list, tuple)) and len(po) == 2 and all(po):
        right, bottom = str(po[0]).upper(), str(po[1]).upper()
        flip = lambda s: "".join(_OPPOSITE.get(ch, ch) for ch in s)  # noqa: E731
        return {"right": right, "left": flip(right), "bottom": bottom, "top": flip(bottom)}
    return None


def nice_length(max_mm: float) -> float:
    """Largest 1/2/5 × 10^k length not above ``max_mm``."""
    if max_mm <= 0:
        return 0.0
    exp = np.floor(np.log10(max_mm))
    for m in (5, 2, 1):
        value = m * 10**exp
        if value <= max_mm:
            return float(value)
    return float(10 ** (exp - 1) * 5)


@lru_cache(maxsize=16)
def _font(size: int):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # very old Pillow
        return ImageFont.load_default()


def _outlined_text(draw: ImageDraw.ImageDraw, xy, text: str, font, fill, outline) -> None:
    x, y = xy
    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, 1), (-1, 1), (1, -1)):
        draw.text((x + dx, y + dy), text, font=font, fill=outline)
    draw.text((x, y), text, font=font, fill=fill)


def annotate(img: Image.Image, mm_per_px: float | None, labels: dict[str, str] | None) -> Image.Image:
    """Copy of an 8-bit image (L or RGB) with a scale bar and orientation letters."""
    if img.mode not in ("L", "RGB"):
        img = img.convert("RGB")
    out = img.copy()
    draw = ImageDraw.Draw(out)
    w, h = out.size
    size = max(10, min(w, h) // 22)
    font = _font(size)
    white, black = (255, 255, 255) if out.mode == "RGB" else 255, (0, 0, 0) if out.mode == "RGB" else 0
    margin = max(3, size // 2)

    if labels:

        def text_box(t):
            box = draw.textbbox((0, 0), t, font=font)
            return box[2] - box[0], box[3] - box[1]

        for side, text in labels.items():
            if not text:
                continue
            tw, th = text_box(text)
            pos = {
                "left": (margin, (h - th) // 2),
                "right": (w - tw - margin, (h - th) // 2),
                "top": ((w - tw) // 2, margin),
                "bottom": ((w - tw) // 2, h - th - margin - size // 3),
            }[side]
            _outlined_text(draw, pos, text, font, white, black)

    if mm_per_px and mm_per_px > 0 and w > 40:
        length_mm = nice_length(0.25 * w * mm_per_px)
        bar = int(round(length_mm / mm_per_px))
        if bar >= 8:
            thick = max(2, size // 5)
            x1 = w - margin - size
            x0 = x1 - bar
            y = h - margin - size - thick
            draw.rectangle([x0 - 1, y - 1, x1 + 1, y + thick + 1], fill=black)
            draw.rectangle([x0, y, x1, y + thick], fill=white)
            label = f"{length_mm:g} mm" if length_mm < 10 or length_mm % 10 else f"{length_mm / 10:g} cm"
            tb = draw.textbbox((0, 0), label, font=font)
            _outlined_text(draw, (x1 - (tb[2] - tb[0]), y - (tb[3] - tb[1]) - thick - 4), label, font, white, black)
    return out


def output_mm_per_px(series: Series, scale: float, fix_aspect: bool) -> float | None:
    """Horizontal pixel size of the exported image, in mm."""
    if not series.spacing:
        return None
    col_mm = series.spacing[2]
    return col_mm / scale if scale > 0 else None

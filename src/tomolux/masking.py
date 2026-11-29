"""Masking of burned-in text in ultrasound images, using the DICOM Ultrasound Regions.

Ultrasound scanners record where the actual image data lies in the *Sequence of
Ultrasound Regions* (0018,6011): one rectangle per B-mode, Doppler, M-mode or trace
area. Patient name, dates and the institution are written by the scanner *outside*
those rectangles, so blacking out everything else removes them without OCR.

The regions are only trusted when they fit the image: files that were resized or
cropped after acquisition keep stale coordinates, and guessing a scale factor would
give a false sense of safety. Such files are reported as "cannot mask automatically".
"""

from __future__ import annotations

import numpy as np
from pydicom.dataset import Dataset

from .i18n import N_

Region = tuple[int, int, int, int]  # x0, y0, x1, y1, inclusive pixel coordinates

# mask_status values stored on Series
NOT_NEEDED = "not_needed"  # no burned-in text expected
AVAILABLE = "available"  # valid regions: text outside them can be removed
UNAVAILABLE = "unavailable"  # text may be present and cannot be located automatically


def ultrasound_regions(ds: Dataset, rows: int, cols: int) -> tuple[list[Region] | None, str]:
    """Valid regions for an image of ``rows`` x ``cols``, or (None, reason)."""
    seq = ds.get("SequenceOfUltrasoundRegions")
    if not seq:
        return None, N_("no Ultrasound Regions in the file")
    regions: list[Region] = []
    for item in seq:
        try:
            x0, y0 = int(item.RegionLocationMinX0), int(item.RegionLocationMinY0)
            x1, y1 = int(item.RegionLocationMaxX1), int(item.RegionLocationMaxY1)
        except (AttributeError, TypeError, ValueError):
            return None, N_("incomplete Ultrasound Regions")
        if not (0 <= x0 <= x1 and 0 <= y0 <= y1):
            return None, N_("malformed Ultrasound Regions")
        # some writers use exclusive maxima (x1 == cols); anything further is stale
        if x1 > cols or y1 > rows:
            return None, N_("Ultrasound Regions do not match the image size (image resized after acquisition?)")
        regions.append((x0, y0, min(x1, cols - 1), min(y1, rows - 1)))
    return regions, ""


def region_mask(shape: tuple[int, int], regions: list[Region]) -> np.ndarray:
    """Boolean (H, W) mask, True inside any region."""
    keep = np.zeros(shape, dtype=bool)
    for x0, y0, x1, y1 in regions:
        keep[y0 : y1 + 1, x0 : x1 + 1] = True
    return keep


def apply_mask(
    pixels: np.ndarray, regions: list[Region], fill: float | int = 0, multiframe: bool = False
) -> np.ndarray:
    """Copy with everything outside ``regions`` set to ``fill``.

    ``pixels`` is one frame (H,W) / (H,W,C), or with ``multiframe`` a stack (N,H,W) / (N,H,W,C).
    """
    h, w = pixels.shape[1:3] if multiframe else pixels.shape[:2]
    keep = region_mask((h, w), regions)
    out = pixels.copy()
    if multiframe:
        out[:, ~keep] = fill
    else:
        out[~keep] = fill
    return out


def parse_rect(text: str) -> Region:
    """'x0,y0,x1,y1' (inclusive pixel coordinates) -> Region; raises ValueError."""
    parts = [p.strip() for p in str(text).replace(";", ",").split(",")]
    if len(parts) != 4:
        raise ValueError(f"expected x0,y0,x1,y1, got {text!r}")
    x0, y0, x1, y1 = (int(float(p)) for p in parts)
    return normalize_rect((x0, y0, x1, y1))


def normalize_rect(rect: Region, shape: tuple[int, int] | None = None) -> Region:
    """Order the corners and, with ``shape`` (rows, cols), clip to the image."""
    x0, y0, x1, y1 = rect
    x0, x1 = sorted((int(x0), int(x1)))
    y0, y1 = sorted((int(y0), int(y1)))
    if min(x0, y0) < 0 and shape is None:
        raise ValueError("rectangle coordinates must not be negative")
    if shape is not None:
        rows, cols = shape
        x0, x1 = max(0, x0), min(cols - 1, x1)
        y0, y1 = max(0, y0), min(rows - 1, y1)
        if x0 > x1 or y0 > y1:
            raise ValueError("rectangle lies outside the image")
    return (x0, y0, x1, y1)


def apply_hide(pixels: np.ndarray, rects: list[Region], fill: float | int = 0, multiframe: bool = False) -> np.ndarray:
    """Copy with everything *inside* ``rects`` set to ``fill`` (manual masks)."""
    out = pixels.copy()
    for x0, y0, x1, y1 in rects:
        if multiframe:
            out[:, y0 : y1 + 1, x0 : x1 + 1] = fill
        else:
            out[y0 : y1 + 1, x0 : x1 + 1] = fill
    return out


def mask_pixels(
    pixels: np.ndarray,
    keep: list[Region] | None,
    hide: list[Region] | None,
    fill: float | int = 0,
    multiframe: bool = False,
) -> np.ndarray:
    """Automatic masking (outside ``keep``) followed by manual masking (inside ``hide``)."""
    out = pixels
    if keep:
        out = apply_mask(out, keep, fill, multiframe)
    if hide:
        out = apply_hide(out, hide, fill, multiframe)
    return out


def visible(shape: tuple[int, int], keep: list[Region] | None, hide: list[Region] | None) -> np.ndarray:
    """Boolean (H, W): pixels that remain visible after masking."""
    vis = region_mask(shape, keep) if keep else np.ones(shape, dtype=bool)
    for x0, y0, x1, y1 in hide or []:
        vis[y0 : y1 + 1, x0 : x1 + 1] = False
    return vis

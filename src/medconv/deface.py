"""Experimental face removal ("defacing") for head CT/MR volumes.

A 3D rendering of a head CT or MR shows a recognisable face. This module removes the
anterior-inferior part of the head (nose, mouth, chin, cheeks, eyes) with a geometric
cut, without registration to an atlas:

1. head mask: CT > -300 HU, MR above 10 % of the bright end of the histogram;
   largest connected component (SimpleITK);
2. head bounding box along the anterior-posterior (rows) and inferior-superior (slices) axes;
3. everything in front of a sloped plane is set to background: from 45 % of the head depth
   at the bottom of the head to the front surface at 55 % of its height (about eye level).

It is a heuristic. Unusual coverage (only part of the head scanned), strong tilt, or
non-axial acquisitions can leave facial features or cut too much, so results must be
checked visually (a contact sheet is a quick way). Only axial volumes are accepted.
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np

from .model import Series

CUT_HEIGHT = 0.55  # fraction of the head height (from the bottom) where the cut reaches the face surface
CUT_DEPTH = 0.45  # fraction of the head depth (from the front) removed at the bottom of the head


class DefaceError(ValueError):
    pass


def _axes(series: Series) -> tuple[bool, bool]:
    """(rows grow towards posterior, slices grow towards superior) for an axial volume."""
    vectors = series.info.get("orientation_vectors")
    if not isinstance(vectors, (list, tuple)) or len(vectors) != 6:
        raise DefaceError("orientation unknown")
    r, c = np.asarray(vectors[:3], float), np.asarray(vectors[3:], float)
    n = np.cross(r, c)
    if abs(n[2]) < 0.8 or abs(c[1]) < 0.7:
        raise DefaceError("only axial head volumes can be defaced")
    return bool(c[1] > 0), bool(n[2] > 0)


def head_mask(volume: np.ndarray, modality: str) -> np.ndarray:
    import SimpleITK as sitk

    threshold = -300.0 if modality == "CT" else 0.1 * float(np.percentile(volume, 99.5))
    mask = volume > threshold
    if not mask.any():
        return mask
    cc = sitk.RelabelComponent(sitk.ConnectedComponent(sitk.GetImageFromArray(mask.astype(np.uint8))))
    return sitk.GetArrayFromImage(cc) == 1


def deface_mask(series: Series, cut_height: float = CUT_HEIGHT, cut_depth: float = CUT_DEPTH) -> np.ndarray:
    """Boolean (N, H, W): True for voxels to blank."""
    if series.is_color or series.num_frames < 10:
        raise DefaceError("defacing needs a grayscale volume of at least 10 slices")
    rows_to_posterior, slices_to_superior = _axes(series)
    volume = np.asarray(series.ensure_decoded(), dtype=np.float32)
    head = head_mask(volume, series.modality)
    if not head.any():
        raise DefaceError("no head found")
    zs = np.nonzero(head.any(axis=(1, 2)))[0]
    ys = np.nonzero(head.any(axis=(0, 2)))[0]
    z_lo, z_hi = int(np.min(zs)), int(np.max(zs))
    y_lo, y_hi = int(np.min(ys)), int(np.max(ys))
    n, h, _w = volume.shape
    z = np.arange(n, dtype=np.float32)
    zn = (z - z_lo) / max(1, z_hi - z_lo)  # 0 = bottom of the head
    if not slices_to_superior:
        zn = 1 - zn
    y = np.arange(h, dtype=np.float32)
    yn = (y - y_lo) / max(1, y_hi - y_lo)  # 0 = front of the head
    if not rows_to_posterior:
        yn = 1 - yn
    limit = cut_depth * (1 - zn / cut_height)  # depth removed at each slice
    cut = yn[None, :] < limit[:, None]  # (N, H)
    return np.broadcast_to(cut[:, :, None], volume.shape).copy()


def deface(series: Series) -> Series:
    """Copy of ``series`` with the face region set to the background value."""
    mask = deface_mask(series)
    volume = np.array(series.ensure_decoded(), dtype=np.float32)
    volume[mask] = float(np.min(volume))
    return replace(series, frames=volume, label=f"{series.label}_defaced", info={**series.info, "defaced": True})

"""Orthogonal reformats (MPR) of grayscale volumes, without interpolation.

Rendering corrects the non-square pixels through ``pixel_aspect``, so a thick-slice
CT still looks anatomically proportioned in coronal/sagittal views.
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np

from .i18n import N_
from .model import Series

PLANES = ("acquired", "axial", "coronal", "sagittal")
_AXIS_PLANE = {0: "sagittal", 1: "coronal", 2: "axial"}  # plane perpendicular to x / y / z


def _axes(series: Series) -> tuple[int, int, int]:
    """Dominant patient axis (0=x,1=y,2=z) of: column index growth, row index growth, slice direction."""
    axes = series.info.get("plane_axes")
    if isinstance(axes, (list, tuple)) and len(axes) == 3:
        return tuple(int(a) for a in axes)  # type: ignore[return-value]
    return (0, 1, 2)  # non-DICOM loaders produce axial stacks


def acquired_plane(series: Series) -> str:
    return _AXIS_PLANE[_axes(series)[2]]


def available_planes(series: Series) -> list[str]:
    if series.is_color or series.kind != "volume" or series.num_frames < 2:
        return ["acquired"]
    return ["acquired", "axial", "coronal", "sagittal"]


def reformat(series: Series, plane: str) -> Series:
    """Return ``series`` resliced along ``plane`` (a new Series sharing no state)."""
    if plane not in PLANES:
        raise ValueError(f"unknown plane '{plane}', use one of {', '.join(PLANES)}")
    if plane == "acquired" or plane not in available_planes(series):
        return series
    row_axis, col_axis, normal_axis = _axes(series)
    if plane == _AXIS_PLANE[normal_axis]:
        return series
    frames = np.asarray(series.ensure_decoded())  # a lazy stack is loaded fully here
    s_slice, s_row, s_col = series.spacing or (1.0, 1.0, 1.0)

    if plane == _AXIS_PLANE[col_axis]:
        # keep rows of the stack fixed: each output frame is frames[:, r, :]
        out = frames[::-1].transpose(1, 0, 2)
        spacing = (s_row, s_slice, s_col)
    elif plane == _AXIS_PLANE[row_axis]:
        out = frames[::-1].transpose(2, 0, 1)
        spacing = (s_col, s_slice, s_row)
    else:  # pragma: no cover - axes are a permutation, one branch always matches
        return series
    _, r, c = spacing
    return replace(
        series,
        label=f"{series.label}_{plane[:3]}",
        frames=out,  # a view: a copy would double the memory of big volumes (1 GB for 1000 CT slices)
        spacing=spacing,
        pixel_aspect=r / c if r > 0 and c > 0 else 1.0,
        plane=plane,
        keep_regions=None,
        hide_regions=[],
        mask_status="unavailable" if series.burned_in_risk else series.mask_status,
        mask_reason=N_("regions apply to the acquired plane only") if series.burned_in_risk else "",
        info={
            **series.info,
            "frames": out.shape[0],
            "rows": out.shape[1],
            "columns": out.shape[2],
            "orientation_vectors": _reformat_vectors(
                series.info.get("orientation_vectors"), plane == _AXIS_PLANE[col_axis]
            ),
        },
    )


def _reformat_vectors(vectors, keeps_columns: bool) -> list[float] | None:
    """Direction cosines of a reformatted plane.

    Slices are stacked along n = row x column (index grows with n) and shown reversed, so
    the new image rows run along -n. The new columns keep the old column direction
    (``keeps_columns``) or take the old row direction.
    """
    if not isinstance(vectors, (list, tuple)) or len(vectors) != 6:
        return None
    r, c = np.asarray(vectors[:3], float), np.asarray(vectors[3:], float)
    n = np.cross(r, c)
    new_r = r if keeps_columns else c
    return [*map(float, new_r), *map(float, -n)]


def mpr_planes(series: Series) -> tuple[str, str] | None:
    """The two reformatted planes for a 3-plane view of a volume.

    Returns (plane indexed by the acquired *row*, plane indexed by the acquired *column*);
    e.g. for an axial acquisition ("coronal", "sagittal").
    """
    if "coronal" not in available_planes(series):
        return None
    row_axis, col_axis, _ = _axes(series)
    return _AXIS_PLANE[col_axis], _AXIS_PLANE[row_axis]

"""Colour lookup tables for grayscale data (nuclear medicine, PET, parametric maps).

Each map is defined by a few control points and interpolated to 256 RGB entries.
Viridis uses ten anchor colours of matplotlib's perceptually uniform map.
"""

from __future__ import annotations

from functools import cache

import numpy as np

_CONTROL: dict[str, list[tuple[float, tuple[int, int, int]]]] = {
    "hot": [(0.0, (0, 0, 0)), (0.375, (255, 0, 0)), (0.75, (255, 255, 0)), (1.0, (255, 255, 255))],
    "hot iron": [  # classic nuclear medicine map: black, blue, purple, red, orange, yellow, white
        (0.0, (0, 0, 0)),
        (0.15, (0, 0, 128)),
        (0.35, (128, 0, 160)),
        (0.55, (230, 0, 50)),
        (0.75, (255, 140, 0)),
        (0.9, (255, 230, 60)),
        (1.0, (255, 255, 255)),
    ],
    "viridis": [
        (i / 9, c)
        for i, c in enumerate(
            [
                (68, 1, 84),
                (72, 40, 120),
                (62, 74, 137),
                (49, 104, 142),
                (38, 130, 142),
                (31, 158, 137),
                (53, 183, 121),
                (109, 205, 89),
                (180, 222, 44),
                (253, 231, 37),
            ]
        )
    ],
    "rainbow": [
        (0.0, (0, 0, 255)),
        (0.25, (0, 255, 255)),
        (0.5, (0, 255, 0)),
        (0.75, (255, 255, 0)),
        (1.0, (255, 0, 0)),
    ],
}
COLORMAPS = ("gray", *_CONTROL)


@cache
def lut(name: str) -> np.ndarray:
    """(256, 3) uint8 table; KeyError for unknown names."""
    if name == "gray":
        ramp = np.arange(256, dtype=np.uint8)
        return np.stack([ramp] * 3, axis=1)
    points = _CONTROL[name]
    x = np.array([p for p, _ in points])
    rgb = np.array([c for _, c in points], float)
    pos = np.linspace(0, 1, 256)
    table = np.stack([np.interp(pos, x, rgb[:, k]) for k in range(3)], axis=1)
    return np.clip(np.rint(table), 0, 255).astype(np.uint8)


def apply_colormap(gray8: np.ndarray, name: str | None) -> np.ndarray:
    """uint8 (H, W) -> RGB (H, W, 3); unchanged for None/'gray'."""
    if not name or name == "gray":
        return gray8
    return lut(name)[gray8]


DEFAULT_BY_MODALITY = {"PT": "hot iron", "NM": "hot iron"}


def default_colormap(modality: str) -> str:
    """Colour map the player starts with: hot iron for PET and nuclear medicine, else gray."""
    return DEFAULT_BY_MODALITY.get(modality, "gray")

"""In-memory representation of a loaded series."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import numpy as np

if TYPE_CHECKING:
    from .lazy import LazyStack

# stills: separate images of one series (e.g. ultrasound captures), browsed one by one, not a clip
Kind = Literal["image", "volume", "cine", "video", "stills"]


def _as_int(value: object) -> int:
    try:
        return int(value)  # type: ignore[call-overload]
    except (TypeError, ValueError):
        return 0


@dataclass
class Series:
    """A displayable/convertible unit: one image, a stack of slices, or a cine loop.

    ``frames`` holds either modality values (float32, shape ``(N, H, W)``) for
    grayscale data, or RGB pixels (uint8, shape ``(N, H, W, 3)``) for color data.
    For encapsulated video (MPEG-2/H.264/HEVC inside DICOM) ``frames`` is ``None``
    until decoded, and ``video_file`` points to the extracted bitstream.
    """

    label: str
    modality: str
    kind: Kind
    frames: np.ndarray | LazyStack | None
    is_color: bool = False
    fps: float | None = None
    default_window: tuple[float, float] | None = None
    invert: bool = False
    pixel_aspect: float = 1.0  # physical height / width of one pixel
    spacing: tuple[float, float, float] | None = None  # (slice, row, column) in mm
    plane: str = "acquired"
    burned_in_risk: bool = False
    keep_regions: list[tuple[int, int, int, int]] | None = None  # ultrasound image areas
    hide_regions: list[tuple[int, int, int, int]] = field(default_factory=list)  # manual masks
    overlay_fn: Callable[[int], np.ndarray | None] | None = None  # DICOM overlay plane of a frame
    mask_status: str = "not_needed"  # see medconv.masking
    mask_reason: str = ""
    video_file: Path | None = None
    source_files: list[Path] = field(default_factory=list)
    info: dict[str, object] = field(default_factory=dict)

    @property
    def num_frames(self) -> int:
        if self.frames is None:
            return _as_int(self.info.get("frames"))
        return int(self.frames.shape[0])

    @property
    def shape(self) -> tuple[int, int]:
        if self.frames is None:
            return _as_int(self.info.get("rows")), _as_int(self.info.get("columns"))
        return int(self.frames.shape[1]), int(self.frames.shape[2])

    @property
    def can_mask(self) -> bool:
        """Something can be blacked out: ultrasound regions and/or manual masks."""
        return bool(self.keep_regions) or bool(self.hide_regions)

    def ensure_decoded(self) -> np.ndarray | LazyStack:
        """Decode encapsulated video into RGB frames if needed."""
        if self.frames is None:
            if self.video_file is None:
                raise ValueError(f"{self.label}: no pixel data")
            from .video import decode_video

            self.frames, fps = decode_video(self.video_file)
            if self.fps is None:
                self.fps = fps
            self.is_color = True
        return self.frames

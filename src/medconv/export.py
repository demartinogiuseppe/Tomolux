"""Write series to standard image/video formats."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import numpy as np
from PIL import Image

from .model import Series
from .render import render_frame, resolve_window, to_pil
from .security import output_path, safe_name
from .video import Mp4Writer, iter_video_frames, transcode_to_mp4

IMAGE_FORMATS = {"png": "PNG", "jpg": "JPEG", "tiff": "TIFF"}
VIDEO_FORMATS = {"mp4", "gif"}
ALL_FORMATS = tuple(IMAGE_FORMATS) + tuple(sorted(VIDEO_FORMATS)) + ("auto",)

DEFAULT_FPS = {"cine": 15.0, "video": 25.0, "volume": 10.0, "image": 1.0}


def auto_formats(series: Series) -> list[str]:
    if series.kind == "image":
        return ["png"]
    if series.kind in ("cine", "video"):
        return ["mp4"]
    return ["png", "mp4"]  # volume: slices + a scroll-through clip


def export_series(
    series: Series,
    outdir: Path,
    formats: list[str],
    window: str | tuple[float, float] | None = None,
    invert: bool | None = None,
    scale: float = 1.0,
    fps: float | None = None,
    fix_aspect: bool = True,
) -> list[Path]:
    """Export ``series`` into ``outdir``; returns written paths."""
    outdir.mkdir(parents=True, exist_ok=True)
    fmts: list[str] = []
    for f in formats:
        for g in auto_formats(series) if f == "auto" else [f]:
            if g not in fmts:
                fmts.append(g)

    written: list[Path] = []
    rate = fps or series.fps or DEFAULT_FPS[series.kind]
    label = safe_name(series.label)

    # Encapsulated video straight to MP4: transcode the bitstream, no decode round-trip.
    if (
        series.kind == "video"
        and "mp4" in fmts
        and series.video_file is not None
        and scale == 1.0
        and fps is None
    ):
        dst = output_path(outdir, f"{label}.mp4")
        transcode_to_mp4(series.video_file, dst)
        written.append(dst)
        fmts.remove("mp4")
        if not fmts:
            return written

    images = _iter_images(series, window, invert, scale, fix_aspect)
    sinks = [_make_sink(fmt, outdir, label, rate) for fmt in fmts]
    count = 0
    for im in images:
        count += 1
        for sink in sinks:
            sink.add(im)
    for sink in sinks:
        written += sink.close(count)
    return written


def _iter_images(series: Series, window, invert, scale: float, fix_aspect: bool) -> Iterator[Image.Image]:
    """Rendered frames, streamed from disk for plain/encapsulated video."""
    if series.frames is None and series.video_file is not None:
        for frame in iter_video_frames(series.video_file):
            yield to_pil(frame, series.pixel_aspect, scale, fix_aspect)
        return
    series.ensure_decoded()
    win = resolve_window(series, window)
    for i in range(series.num_frames):
        yield to_pil(render_frame(series, i, win, invert), series.pixel_aspect, scale, fix_aspect)


class _ImageSink:
    def __init__(self, outdir: Path, label: str, fmt: str):
        self.outdir, self.label, self.fmt = outdir, label, fmt
        self.paths: list[Path] = []
        self.folder = output_path(outdir, label)

    def add(self, im: Image.Image) -> None:
        # Write into a sub-folder; a single frame is moved up on close().
        self.folder.mkdir(parents=True, exist_ok=True)
        dst = self.folder / f"{self.label}_{len(self.paths) + 1:05d}.{self.fmt}"
        im.save(dst, IMAGE_FORMATS[self.fmt], **({"quality": 95} if self.fmt == "jpg" else {}))
        self.paths.append(dst)

    def close(self, count: int) -> list[Path]:
        if len(self.paths) == 1:
            single = output_path(self.outdir, f"{self.label}.{self.fmt}")
            self.paths[0].replace(single)
            try:
                self.folder.rmdir()
            except OSError:
                pass
            return [single]
        width = max(4, len(str(len(self.paths))))
        final = []
        for i, p in enumerate(self.paths, 1):
            q = p.with_name(f"{self.label}_{i:0{width}d}.{self.fmt}")
            if q != p:
                p.replace(q)
            final.append(q)
        return final


class _Mp4Sink:
    def __init__(self, dst: Path, fps: float):
        self.dst, self.fps = dst, fps
        self.writer: Mp4Writer | None = None

    def add(self, im: Image.Image) -> None:
        arr = np.asarray(im)
        if self.writer is None:
            self.writer = Mp4Writer(self.dst, arr.shape[1], arr.shape[0], self.fps)
        self.writer.add(arr)

    def close(self, count: int) -> list[Path]:
        if self.writer is None:
            return []
        self.writer.close()
        return [self.dst]


class _GifSink:
    def __init__(self, dst: Path, fps: float):
        self.dst, self.fps = dst, fps
        self.frames: list[Image.Image] = []

    def add(self, im: Image.Image) -> None:
        self.frames.append(im if im.mode in ("L", "RGB") else im.convert("RGB"))

    def close(self, count: int) -> list[Path]:
        if not self.frames:
            return []
        self.frames[0].save(
            self.dst, save_all=True, append_images=self.frames[1:],
            duration=max(20, round(1000.0 / self.fps)), loop=0, optimize=False,
        )
        return [self.dst]


def _make_sink(fmt: str, outdir: Path, label: str, fps: float):
    if fmt in IMAGE_FORMATS:
        return _ImageSink(outdir, label, fmt)
    if fmt == "mp4":
        return _Mp4Sink(output_path(outdir, f"{label}.mp4"), fps)
    if fmt == "gif":
        return _GifSink(output_path(outdir, f"{label}.gif"), fps)
    raise ValueError(f"unknown format '{fmt}'")

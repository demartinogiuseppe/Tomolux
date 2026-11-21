"""Write series to standard image/video formats."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from .model import Series
from .render import render_frame, resolve_window, to_pil
from .video import transcode_to_mp4, write_mp4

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

    # Encapsulated video straight to MP4: transcode the bitstream, no decode round-trip.
    if (
        series.kind == "video"
        and "mp4" in fmts
        and series.video_file is not None
        and scale == 1.0
        and fps is None
    ):
        dst = outdir / f"{series.label}.mp4"
        transcode_to_mp4(series.video_file, dst)
        written.append(dst)
        fmts.remove("mp4")
        if not fmts:
            return written

    series.ensure_decoded()
    win = resolve_window(series, window)
    images: list[Image.Image] = [
        to_pil(render_frame(series, i, win, invert), series.pixel_aspect, scale, fix_aspect)
        for i in range(series.num_frames)
    ]

    for fmt in fmts:
        if fmt in IMAGE_FORMATS:
            written += _write_images(images, outdir, series.label, fmt)
        elif fmt == "mp4":
            dst = outdir / f"{series.label}.mp4"
            import numpy as np

            write_mp4([np.asarray(im) for im in images], dst, rate)
            written.append(dst)
        elif fmt == "gif":
            dst = outdir / f"{series.label}.gif"
            frames = [im.convert("RGB") if im.mode not in ("L", "RGB") else im for im in images]
            frames[0].save(
                dst,
                save_all=True,
                append_images=frames[1:],
                duration=max(20, round(1000.0 / rate)),
                loop=0,
                optimize=False,
            )
            written.append(dst)
        else:
            raise ValueError(f"unknown format '{fmt}'")
    return written


def _write_images(images: list[Image.Image], outdir: Path, label: str, fmt: str) -> list[Path]:
    pil_fmt = IMAGE_FORMATS[fmt]
    opts = {"quality": 95} if fmt == "jpg" else {}
    if len(images) == 1:
        dst = outdir / f"{label}.{fmt}"
        images[0].save(dst, pil_fmt, **opts)
        return [dst]
    folder = outdir / label
    folder.mkdir(parents=True, exist_ok=True)
    width = max(4, len(str(len(images))))
    out = []
    for i, im in enumerate(images, 1):
        dst = folder / f"{label}_{i:0{width}d}.{fmt}"
        im.save(dst, pil_fmt, **opts)
        out.append(dst)
    return out

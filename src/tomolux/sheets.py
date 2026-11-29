"""Contact sheets: many frames or slices of a series on one page (PNG or multi-page PDF)."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from . import __version__
from .annotate import _font, annotate, orientation_labels
from .i18n import tr
from .model import Series
from .render import render_frame, resolve_window, to_pil
from .security import output_path

PAGE_COLS, PAGE_ROWS = 4, 5  # tiles per PDF page (portrait)


def sheet_indices(n: int, tiles: int) -> list[int]:
    """Evenly spaced frame indices, first and last included."""
    if n <= 0:
        return []
    k = max(1, min(tiles, n))
    return sorted({int(round(v)) for v in np.linspace(0, n - 1, k)})


def _tile(series: Series, index: int, win, invert, mask: bool, size: int, labels, extra) -> Image.Image:
    pix = render_frame(series, index, win, invert, mask=mask, **extra)
    img = to_pil(pix, series.pixel_aspect).convert("RGB")
    img.thumbnail((size, size), Image.Resampling.LANCZOS)
    if labels:
        img = annotate(img, None, labels)
    tile = Image.new("RGB", (size, size), "black")
    tile.paste(img, ((size - img.width) // 2, (size - img.height) // 2))
    draw = ImageDraw.Draw(tile)
    draw.text((4, size - 16), f"{index + 1}", font=_font(12), fill=(255, 220, 0))
    return tile


def _page(tiles: list[Image.Image], cols: int, size: int, title: str, footer: str) -> Image.Image:
    rows = math.ceil(len(tiles) / cols)
    gap, head, foot = 4, 34, 22
    width = cols * size + (cols + 1) * gap
    height = head + rows * size + (rows + 1) * gap + foot
    page = Image.new("RGB", (width, height), (24, 24, 24))
    draw = ImageDraw.Draw(page)
    draw.text((gap * 2, 8), title, font=_font(16), fill="white")
    draw.text((gap * 2, height - foot + 3), footer, font=_font(11), fill=(200, 80, 80))
    for i, tile in enumerate(tiles):
        r, c = divmod(i, cols)
        page.paste(tile, (gap + c * (size + gap), head + gap + r * (size + gap)))
    return page


def contact_sheet(
    series: Series,
    outdir: Path,
    label: str,
    formats: list[str],
    window=None,
    invert: bool | None = None,
    mask: bool = False,
    tiles: int = 30,
    tile_size: int = 256,
    orientation: bool = False,
    colormap: str | None = None,
    slab=None,
    overlays: bool = False,
) -> list[Path]:
    """Write ``label_sheet.png`` and/or ``label_sheet.pdf``; returns the paths."""
    series.ensure_decoded()
    win = resolve_window(series, window)
    indices = sheet_indices(series.num_frames, tiles)
    labels = orientation_labels(series) if orientation else None
    extra = {"colormap": colormap, "slab": slab if not series.is_color else None, "overlays": overlays}
    images = [_tile(series, i, win, invert, mask, tile_size, labels, extra) for i in indices]
    title = f"{label} · {series.modality or series.info.get('format', '')} · {tr(series.kind)} · " + tr(
        "{n} of {total} frames", n=len(indices), total=series.num_frames
    )
    # the built-in font has no em dash
    footer = f"Tomolux {__version__} · " + tr("Not a medical device — not for diagnostic use").replace("—", "-")
    written: list[Path] = []
    if "sheet" in formats:
        cols = max(1, min(len(images), math.ceil(math.sqrt(len(images) * 4 / 3))))
        dst = output_path(outdir, f"{label}_sheet.png")
        _page(images, cols, tile_size, title, footer).save(dst, "PNG")
        written.append(dst)
    if "pdf" in formats:
        per_page = PAGE_COLS * PAGE_ROWS
        pages = [
            _page(images[i : i + per_page], PAGE_COLS, tile_size, title, footer)
            for i in range(0, len(images), per_page)
        ]
        dst = output_path(outdir, f"{label}_sheet.pdf")
        pages[0].save(
            dst,
            "PDF",
            save_all=True,
            append_images=pages[1:],
            resolution=150,
            title=f"{label} contact sheet",
            author="",
            producer=f"Tomolux {__version__}",
            creator="Tomolux",
        )
        written.append(dst)
    return written

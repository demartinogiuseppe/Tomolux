"""Defences against malicious or malformed input files.

Input files (DICOM from a CD, files downloaded from the internet, ...) are untrusted:
- strings taken from them never reach a file system path unsanitised;
- header formats that point to a separate data file may only point inside their own folder;
- memory use is bounded before decoding;
- ffmpeg may only open local files, with a fixed list of video demuxers.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

_UNSAFE = re.compile(r"[^A-Za-z0-9_.-]+")


def safe_name(text: str, fallback: str = "series", max_len: int = 100) -> str:
    """A file-name component without separators, traversal or control characters."""
    name = _UNSAFE.sub("_", str(text)).strip("._-")
    name = re.sub(r"\.{2,}", ".", name)[:max_len].strip("._-")
    return name or fallback


_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def printable(text: object) -> str:
    """Strip control characters (terminal escape sequences) from text quoted from input files."""
    return _CONTROL.sub("?", str(text))


def output_path(outdir: Path, name: str) -> Path:
    """``outdir / name`` after checking the result cannot escape ``outdir``."""
    dst = outdir / name
    root = outdir.resolve()
    if not dst.resolve().is_relative_to(root) or dst.name != name:
        raise ValueError(f"refusing to write outside the output folder: {name!r}")
    return dst


class UnsafeReference(ValueError):
    """A header points to a data file outside its own folder."""


def contained_file(header: Path, reference: str) -> Path:
    """Resolve a data-file reference written inside ``header``.

    Only regular files in the header's folder (or below it) are allowed: no absolute
    paths elsewhere, no ``..``, no symlinks leading out, no devices or pipes.
    """
    ref = reference.strip().strip('"').replace("\\", "/")
    if not ref:
        raise UnsafeReference(f"{header.name}: empty data file reference")
    base = header.parent.resolve()
    target = (base / ref).resolve()
    if not target.is_relative_to(base):
        raise UnsafeReference(f"{header.name}: data file {reference!r} is outside the header's folder")
    if not target.is_file():
        raise UnsafeReference(f"{header.name}: data file {reference!r} not found or not a regular file")
    return target


def max_bytes() -> int:
    """Upper bound for one decoded series (default 4 GiB, env TOMOLUX_MAX_MEMORY_MB)."""
    try:
        mb = int(os.environ.get("TOMOLUX_MAX_MEMORY_MB", "4096"))
    except ValueError:
        mb = 4096
    return max(64, mb) * 1024 * 1024


def check_size(nbytes: float, what: str) -> None:
    limit = max_bytes()
    if nbytes > limit:
        raise MemoryError(
            f"{what}: would need {nbytes / 2**20:.0f} MB, above the {limit >> 20} MB limit "
            "(raise TOMOLUX_MAX_MEMORY_MB if the file is genuine)"
        )


# ffmpeg: local files only, and only real video demuxers (no playlists, concat, images, devices).
FFMPEG_INPUT_PARAMS = [
    "-protocol_whitelist",
    "file,pipe",
    "-format_whitelist",
    "avi,mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,mpeg,mpegts,mpegvideo,m4v,h264,hevc,asf,mjpeg,flv",
]

"""ffmpeg helpers (via the static binary shipped with imageio-ffmpeg)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import imageio_ffmpeg
import numpy as np


def ffmpeg_exe() -> str:
    return imageio_ffmpeg.get_ffmpeg_exe()


def decode_video(path: Path) -> tuple[np.ndarray, float | None]:
    """Decode a video/bitstream into RGB uint8 frames (N,H,W,3) and its frame rate."""
    reader = imageio_ffmpeg.read_frames(str(path), pix_fmt="rgb24")
    meta = next(reader)
    w, h = meta["size"]
    frames = [np.frombuffer(buf, np.uint8).reshape(h, w, 3) for buf in reader]
    if not frames:
        raise ValueError(f"{path.name}: no decodable video frames")
    fps = meta.get("fps")
    return np.stack(frames), (float(fps) if fps else None)


def _even(n: int) -> int:
    return n + (n % 2)


def write_mp4(frames: list[np.ndarray], path: Path, fps: float, crf: int = 18) -> None:
    """Encode uint8 frames (gray or RGB, same size) as H.264/yuv420p MP4.

    Frames are padded to even dimensions (required by yuv420p); no metadata is copied.
    """
    if not frames:
        raise ValueError("no frames to encode")
    h, w = frames[0].shape[:2]
    W, H = _even(w), _even(h)
    writer = imageio_ffmpeg.write_frames(
        str(path),
        (W, H),
        fps=fps,
        codec="libx264",
        pix_fmt_in="rgb24",
        pix_fmt_out="yuv420p",
        macro_block_size=1,
        quality=None,
        output_params=["-crf", str(crf), "-map_metadata", "-1", "-movflags", "+faststart"],
        ffmpeg_log_level="error",
    )
    writer.send(None)
    for f in frames:
        if f.ndim == 2:
            f = np.repeat(f[:, :, None], 3, axis=2)
        if (H, W) != f.shape[:2]:
            f = np.pad(f, ((0, H - f.shape[0]), (0, W - f.shape[1]), (0, 0)), mode="edge")
        writer.send(np.ascontiguousarray(f))
    writer.close()


def transcode_to_mp4(src: Path, dst: Path, crf: int = 18) -> None:
    """Re-encode an extracted bitstream (MPEG-2/H.264/HEVC) to a standard MP4."""
    cmd = [
        ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(src),
        "-map", "0:v:0", "-map_metadata", "-1",
        "-c:v", "libx264", "-crf", str(crf), "-pix_fmt", "yuv420p",
        "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2",
        "-movflags", "+faststart", str(dst),
    ]
    subprocess.run(cmd, check=True, capture_output=True)

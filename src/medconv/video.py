"""ffmpeg helpers (via the static binary shipped with imageio-ffmpeg)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import imageio_ffmpeg
import numpy as np

from .security import FFMPEG_INPUT_PARAMS, check_size


def ffmpeg_exe() -> str:
    return imageio_ffmpeg.get_ffmpeg_exe()


MAX_DECODE_BYTES = 3 * 1024**3


def iter_video_frames(path: Path):
    """Yield RGB uint8 frames one at a time."""
    reader = imageio_ffmpeg.read_frames(str(path), pix_fmt="rgb24", input_params=FFMPEG_INPUT_PARAMS)
    meta = next(reader)
    w, h = meta["size"]
    try:
        for buf in reader:
            yield np.frombuffer(buf, np.uint8).reshape(h, w, 3)
    finally:
        reader.close()


def decode_video(path: Path, max_bytes: int = MAX_DECODE_BYTES) -> tuple[np.ndarray, float | None]:
    """Decode a whole video into RGB uint8 frames (N,H,W,3) and its frame rate.

    Raises ``MemoryError`` beyond ``max_bytes``; exporting still works by streaming.
    """
    reader = imageio_ffmpeg.read_frames(str(path), pix_fmt="rgb24", input_params=FFMPEG_INPUT_PARAMS)
    meta = next(reader)
    w, h = meta["size"]
    frames, total = [], 0
    try:
        for buf in reader:
            total += len(buf)
            if total > max_bytes:
                raise MemoryError(f"{path.name}: video too large to load in memory ({max_bytes >> 20} MB limit)")
            frames.append(np.frombuffer(buf, np.uint8).reshape(h, w, 3))
    finally:
        reader.close()
    if not frames:
        raise ValueError(f"{path.name}: no decodable video frames")
    fps = meta.get("fps")
    return np.stack(frames), (float(fps) if fps else None)


def _even(n: int) -> int:
    return n + (n % 2)


class Mp4Writer:
    """Incremental H.264/yuv420p MP4 encoder; pads to even size, copies no metadata."""

    def __init__(self, path: Path, width: int, height: int, fps: float, crf: int = 18):
        self.W, self.H = _even(width), _even(height)
        self._gen = imageio_ffmpeg.write_frames(
            str(path), (self.W, self.H), fps=fps, codec="libx264",
            pix_fmt_in="rgb24", pix_fmt_out="yuv420p", macro_block_size=1, quality=None,
            output_params=["-crf", str(crf), "-map_metadata", "-1", "-movflags", "+faststart"],
            ffmpeg_log_level="error",
        )
        self._gen.send(None)

    def add(self, frame: np.ndarray) -> None:
        if frame.ndim == 2:
            frame = np.repeat(frame[:, :, None], 3, axis=2)
        h, w = frame.shape[:2]
        if (h, w) != (self.H, self.W):
            frame = np.pad(frame, ((0, self.H - h), (0, self.W - w), (0, 0)), mode="edge")
        self._gen.send(np.ascontiguousarray(frame))

    def close(self) -> None:
        self._gen.close()


def write_mp4(frames: list[np.ndarray], path: Path, fps: float, crf: int = 18) -> None:
    """Encode uint8 frames (gray or RGB, same size) as an MP4."""
    if not frames:
        raise ValueError("no frames to encode")
    w = Mp4Writer(path, frames[0].shape[1], frames[0].shape[0], fps, crf)
    for f in frames:
        w.add(f)
    w.close()


def transcode_to_mp4(src: Path, dst: Path, crf: int = 18) -> None:
    """Re-encode an extracted bitstream (MPEG-2/H.264/HEVC) to a standard MP4."""
    cmd = [
        ffmpeg_exe(), "-y", "-loglevel", "error", *FFMPEG_INPUT_PARAMS, "-i", str(src),
        "-map", "0:v:0", "-map_metadata", "-1",
        "-c:v", "libx264", "-crf", str(crf), "-pix_fmt", "yuv420p",
        "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2",
        "-movflags", "+faststart", str(dst),
    ]
    subprocess.run(cmd, check=True, capture_output=True)

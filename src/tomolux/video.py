"""ffmpeg helpers (via the static binary shipped with imageio-ffmpeg)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import imageio_ffmpeg
import numpy as np

from .security import FFMPEG_INPUT_PARAMS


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


VIDEO_CODECS = ("h264", "h265", "ffv1")
CODEC_EXT = {"h264": ".mp4", "h265": ".mp4", "ffv1": ".mkv"}


class VideoWriter:
    """Incremental encoder; copies no metadata.

    - ``h264``: 8-bit H.264 (yuv420p) MP4, plays everywhere.
    - ``h265``: 10-bit HEVC (yuv420p10le, full range) MP4: 1024 grey levels instead of 256.
    - ``ffv1``: lossless FFV1 in MKV; 16-bit grey (gray16le) is stored bit-exact.
    Frames: uint8 grey/RGB, or uint16 grey for h265/ffv1.
    """

    def __init__(
        self,
        path: Path,
        width: int,
        height: int,
        fps: float,
        codec: str = "h264",
        sixteen_bit: bool = False,
        crf: int = 18,
    ):
        if codec not in VIDEO_CODECS:
            raise ValueError(f"unknown video codec '{codec}'")
        if sixteen_bit and codec == "h264":
            raise ValueError("H.264 output is 8-bit; use h265 (10-bit) or ffv1 (lossless 16-bit)")
        self.sixteen = sixteen_bit
        self.pad = codec != "ffv1"  # 4:2:0 needs even dimensions
        self.W, self.H = (_even(width), _even(height)) if self.pad else (width, height)
        if codec == "h265":
            # x265 crashes or rejects some small/odd sizes (e.g. 48x32, 128x8): pad to
            # multiples of 16, at least 64x64 (edge pixels are repeated)
            self.W, self.H = max(64, -(-width // 16) * 16), max(64, -(-height // 16) * 16)
        params = ["-map_metadata", "-1"]
        if codec == "h264":
            vcodec, pix_out = "libx264", "yuv420p"
            params += ["-crf", str(crf), "-movflags", "+faststart"]
        elif codec == "h265":
            vcodec, pix_out = "libx265", "yuv420p10le"
            params += [
                "-crf",
                str(crf),
                "-tag:v",
                "hvc1",
                "-x265-params",
                "log-level=error",
                "-vf",
                "scale=out_range=full",
                "-color_range",
                "pc",
                "-movflags",
                "+faststart",
            ]
        else:
            vcodec = "ffv1"
            pix_out = "gray16le" if sixteen_bit else "rgb24"
            params += ["-level", "3", "-g", "1", "-slicecrc", "1"]
        self._gen = imageio_ffmpeg.write_frames(
            str(path),
            (self.W, self.H),
            fps=fps,
            codec=vcodec,
            pix_fmt_in="gray16le" if sixteen_bit else "rgb24",
            pix_fmt_out=pix_out,
            macro_block_size=1,
            quality=None,
            output_params=params,
            ffmpeg_log_level="error",
        )
        self._gen.send(None)

    def add(self, frame: np.ndarray) -> None:
        if self.sixteen:
            if frame.ndim != 2 or frame.dtype != np.uint16:
                raise ValueError("16-bit video needs uint16 greyscale frames")
        elif frame.ndim == 2:
            frame = np.repeat(frame[:, :, None], 3, axis=2)
        h, w = frame.shape[:2]
        if (h, w) != (self.H, self.W):
            pad = ((0, self.H - h), (0, self.W - w)) + (((0, 0),) if frame.ndim == 3 else ())
            frame = np.pad(frame, pad, mode="edge")
        self._gen.send(np.ascontiguousarray(frame.astype("<u2") if self.sixteen else frame))

    def close(self) -> None:
        self._gen.close()


class Mp4Writer(VideoWriter):
    """Backwards-compatible 8-bit H.264 writer."""

    def __init__(self, path: Path, width: int, height: int, fps: float, crf: int = 18):
        super().__init__(path, width, height, fps, "h264", False, crf)


def read_gray16(path: Path) -> np.ndarray:
    """Decode a video as uint16 greyscale frames (used to verify lossless output)."""
    reader = imageio_ffmpeg.read_frames(
        str(path), pix_fmt="gray16le", bits_per_pixel=16, input_params=FFMPEG_INPUT_PARAMS
    )
    meta = next(reader)
    w, h = meta["size"]
    try:
        return np.stack([np.frombuffer(b, "<u2").reshape(h, w) for b in reader])
    finally:
        reader.close()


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
        ffmpeg_exe(),
        "-y",
        "-loglevel",
        "error",
        *FFMPEG_INPUT_PARAMS,
        "-i",
        str(src),
        "-map",
        "0:v:0",
        "-map_metadata",
        "-1",
        "-c:v",
        "libx264",
        "-crf",
        str(crf),
        "-pix_fmt",
        "yuv420p",
        "-vf",
        "pad=ceil(iw/2)*2:ceil(ih/2)*2",
        "-movflags",
        "+faststart",
        str(dst),
    ]
    subprocess.run(cmd, check=True, capture_output=True)

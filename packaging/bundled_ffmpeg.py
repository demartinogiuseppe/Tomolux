"""Point imageio-ffmpeg at the ffmpeg program bundled with the app (built from source)."""

import os
import sys
from pathlib import Path


def use_bundled_ffmpeg() -> None:
    if not getattr(sys, "frozen", False) or os.environ.get("IMAGEIO_FFMPEG_EXE"):
        return
    base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    exe = base / "ffmpeg" / ("ffmpeg.exe" if sys.platform == "win32" else "ffmpeg")
    if exe.is_file():
        os.environ["IMAGEIO_FFMPEG_EXE"] = str(exe)

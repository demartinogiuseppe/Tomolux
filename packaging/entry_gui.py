"""Entry point of the standalone desktop app (tomolux-view)."""

import multiprocessing
import sys

from bundled_ffmpeg import use_bundled_ffmpeg

use_bundled_ffmpeg()  # before tomolux imports imageio-ffmpeg

from tomolux.gui.app import main  # noqa: E402

if __name__ == "__main__":
    multiprocessing.freeze_support()  # the isolated decoder worker runs this executable
    sys.exit(main(sys.argv))

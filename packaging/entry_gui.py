"""Entry point of the standalone desktop app (medconv-view)."""

import multiprocessing
import sys

from medconv.gui.app import main

if __name__ == "__main__":
    multiprocessing.freeze_support()  # the isolated decoder worker runs this executable
    sys.exit(main(sys.argv))

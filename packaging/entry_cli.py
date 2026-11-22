"""Entry point of the standalone command line tool (medconv)."""

import multiprocessing
import sys

from medconv.cli import main

if __name__ == "__main__":
    multiprocessing.freeze_support()  # the isolated decoder worker runs this executable
    sys.exit(main())

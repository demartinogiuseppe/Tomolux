"""Entry point of the standalone desktop app (medconv-view)."""

import sys

from medconv.gui.app import main

if __name__ == "__main__":
    sys.exit(main(sys.argv))

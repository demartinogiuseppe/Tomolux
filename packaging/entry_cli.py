"""Entry point of the standalone command line tool (medconv)."""

import sys

from medconv.cli import main

if __name__ == "__main__":
    sys.exit(main())

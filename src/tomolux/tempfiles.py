"""Private temporary storage that is removed when the process exits.

Extracted video bitstreams are pixel data and can contain patient information
(burned-in text), so they live in a 0700 directory and are deleted at exit.
"""

from __future__ import annotations

import atexit
import shutil
import tempfile
from pathlib import Path

_DIRS: list[Path] = []


def private_tempdir() -> Path:
    path = Path(tempfile.mkdtemp(prefix="tomolux_"))  # mode 0700
    _DIRS.append(path)
    return path


@atexit.register
def cleanup() -> None:
    while _DIRS:
        shutil.rmtree(_DIRS.pop(), ignore_errors=True)

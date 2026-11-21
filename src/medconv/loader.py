"""Find input files and load them as series, whatever the format."""

from __future__ import annotations

import warnings
from pathlib import Path

from .dicom import is_dicom, load_series
from .model import Series

SKIP_NAMES = {"DICOMDIR"}


def collect_files(inputs: list[Path], recursive: bool = True) -> list[Path]:
    files: list[Path] = []
    for p in inputs:
        if p.is_dir():
            it = p.rglob("*") if recursive else p.iterdir()
            files.extend(sorted(f for f in it if f.is_file()))
        elif p.is_file():
            files.append(p)
        else:
            warnings.warn(f"not found: {p}")
    return [f for f in files if f.name not in SKIP_NAMES and not f.name.startswith(".")]


def load(inputs: list[Path], recursive: bool = True) -> tuple[list[Series], list[Path]]:
    """Load everything under ``inputs``. Returns (series, unrecognised files)."""
    dicom_files, other = [], []
    for f in collect_files(inputs, recursive):
        (dicom_files if is_dicom(f) else other).append(f)
    return load_series(dicom_files), other

"""Find input files and load them as series, whatever the format."""

from __future__ import annotations

import warnings
from pathlib import Path

from .dicom import is_dicom, load_series
from .formats import LOADERS, detect, is_companion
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
    files = collect_files(inputs, recursive)
    file_set = set(files)
    dicom_files: list[Path] = []
    other: list[Path] = []
    series: list[Series] = []
    for f in files:
        kind = detect(f)
        if kind is not None:
            try:
                series.extend(LOADERS[kind](f))
            except Exception as exc:  # noqa: BLE001 - report and continue with other files
                first = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
                warnings.warn(f"skipping {f.name}: {first}")
        elif is_companion(f, file_set):
            continue
        elif is_dicom(f):
            dicom_files.append(f)
        else:
            other.append(f)
    series = load_series(dicom_files) + sorted(series, key=lambda s: s.label)
    _unique(series)
    return series, other


def _unique(series: list[Series]) -> None:
    seen: dict[str, int] = {}
    for s in series:
        n = seen.get(s.label, 0) + 1
        seen[s.label] = n
        if n > 1:
            s.label = f"{s.label}_{n}"

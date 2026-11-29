"""Find input files and load them as series, whatever the format."""

from __future__ import annotations

import warnings
from collections.abc import Callable
from pathlib import Path

from .dicom import is_dicom, load_series
from .formats import LOADERS, detect, is_companion
from .i18n import N_
from .model import Series

SKIP_NAMES = {"DICOMDIR"}
Progress = Callable[[str, int, int], None]  # (stage, done, total)


def dicomdir_files(dicomdir: Path) -> list[Path] | None:
    """Files listed in a DICOMDIR (exam CDs/DVDs), or None if it cannot be used.

    Only references that resolve inside the DICOMDIR's folder are returned.
    """
    try:
        from pydicom.fileset import FileSet

        fs = FileSet(dicomdir)
    except Exception as exc:  # noqa: BLE001 - fall back to scanning the folder
        warnings.warn(f"{dicomdir}: unreadable DICOMDIR ({exc}); scanning the folder instead", stacklevel=2)
        return None
    root = dicomdir.parent.resolve()
    files: list[Path] = []
    for instance in fs:
        try:
            path = Path(instance.path).resolve()
        except Exception:  # noqa: BLE001
            continue
        if path.is_relative_to(root) and path.is_file():
            files.append(path)
    return files or None


def collect_files(inputs: list[Path], recursive: bool = True) -> list[Path]:
    files: list[Path] = []
    for p in inputs:
        if p.is_dir():
            listed = dicomdir_files(p / "DICOMDIR") if (p / "DICOMDIR").is_file() else None
            if listed is not None:
                files.extend(listed)
                continue
            it = p.rglob("*") if recursive else p.iterdir()
            files.extend(sorted(f for f in it if f.is_file()))
        elif p.is_file():
            if p.name.upper() == "DICOMDIR":
                files.extend(dicomdir_files(p) or [])
            else:
                files.append(p)
        else:
            warnings.warn(f"not found: {p}", stacklevel=2)
    unique = list(dict.fromkeys(files))
    return [f for f in unique if f.name.upper() not in SKIP_NAMES and not f.name.startswith(".")]


def load(
    inputs: list[Path], recursive: bool = True, progress: Progress | None = None
) -> tuple[list[Series], list[Path]]:
    """Load everything under ``inputs``. Returns (series, unrecognised files).

    ``progress(stage, done, total)`` is called while scanning and loading.
    """
    report = progress or (lambda stage, done, total: None)
    report(N_("Looking for files"), 0, 0)
    files = collect_files(inputs, recursive)
    file_set = set(files)
    dicom_files: list[Path] = []
    other: list[Path] = []
    series: list[Series] = []
    total = len(files)
    for n, f in enumerate(files, 1):
        if n == 1 or n % 50 == 0 or n == total:
            report(N_("Identifying files"), n, total)
        kind = detect(f)
        if kind is not None:
            try:
                series.extend(LOADERS[kind](f))
            except Exception as exc:  # noqa: BLE001 - report and continue with other files
                first = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
                warnings.warn(f"skipping {f.name}: {first}", stacklevel=2)
        elif is_companion(f, file_set):
            continue
        elif is_dicom(f):
            dicom_files.append(f)
        else:
            other.append(f)
    series = load_series(dicom_files, progress) + sorted(series, key=lambda s: s.label)
    _unique(series)
    return series, other


def _unique(series: list[Series]) -> None:
    seen: dict[str, int] = {}
    for s in series:
        n = seen.get(s.label, 0) + 1
        seen[s.label] = n
        if n > 1:
            s.label = f"{s.label}_{n}"

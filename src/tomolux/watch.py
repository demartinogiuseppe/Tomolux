"""Watch folder: convert new exams automatically with a set of export options.

New files are processed once they have stopped changing for ``settle`` seconds (so an
exam still being copied is not converted half-way). Processed files are remembered in
``<output>/.tomolux_watch.json`` by a hash of their relative path, size and timestamp:
no paths are written in clear (folder names often contain patient names).
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .i18n import tr
from .loader import collect_files, load
from .pipeline import Report, convert_series
from .profiles import ExportOptions

STATE_NAME = ".tomolux_watch.json"


def _key(root: Path, path: Path, stat) -> str:
    rel = str(path.relative_to(root)) if path.is_relative_to(root) else str(path)
    return hashlib.sha1(f"{rel}|{stat.st_size}|{stat.st_mtime_ns}".encode()).hexdigest()


@dataclass
class WatchState:
    processed: set[str] = field(default_factory=set)
    pending: dict[Path, tuple[int, int, float]] = field(default_factory=dict)  # size, mtime, last change

    @classmethod
    def load(cls, path: Path) -> WatchState:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return cls(processed=set(data.get("processed", [])))
        except (OSError, ValueError):
            return cls()

    def save(self, path: Path) -> None:
        path.write_text(json.dumps({"processed": sorted(self.processed)}), encoding="utf-8")


def scan_once(
    indir: Path,
    outdir: Path,
    opts: ExportOptions,
    state: WatchState,
    report: Report,
    settle: float,
    now: float | None = None,
) -> int:
    """One polling round. Returns the number of files converted in this round."""
    now = time.time() if now is None else now
    out_resolved = outdir.resolve()
    current: dict[Path, tuple[int, int]] = {}
    for f in collect_files([indir]):
        if f.resolve().is_relative_to(out_resolved) or f.name in (STATE_NAME, ".medconv_watch.json"):
            continue  # never re-read our own output
        try:
            st = f.stat()
        except OSError:
            continue
        if _key(indir, f, st) in state.processed:
            continue
        current[f] = (st.st_size, st.st_mtime_ns)
    # track changes; a file is ready once it has not changed for `settle` seconds
    for f, (size, mtime) in current.items():
        prev = state.pending.get(f)
        if prev is None or prev[:2] != (size, mtime):
            state.pending[f] = (size, mtime, now)
    for f in list(state.pending):
        if f not in current:
            del state.pending[f]
    ready = [f for f, (_s, _m, changed) in state.pending.items() if now - changed >= settle]
    if not ready or len(ready) < len(state.pending):
        return 0  # wait until everything that arrived together has settled
    series, _other = load(ready)
    if series:
        report("info", tr("{n} new file(s): converting {m} series", n=len(ready), m=len(series)))
        convert_series(series, outdir, opts, report)
    for f in ready:
        try:
            state.processed.add(_key(indir, f, f.stat()))
        except OSError:
            pass
        state.pending.pop(f, None)
    return len(ready)


def watch(
    indir: Path,
    outdir: Path,
    opts: ExportOptions,
    report: Report,
    interval: float = 5.0,
    settle: float = 10.0,
    once: bool = False,
    should_stop: Callable[[], bool] = lambda: False,
) -> None:
    outdir.mkdir(parents=True, exist_ok=True)
    state_path = outdir / STATE_NAME
    legacy = outdir / ".medconv_watch.json"  # written before the rename (0.2.x)
    state = WatchState.load(legacy if legacy.is_file() and not state_path.exists() else state_path)
    if once:  # process what is there now, without waiting for files to settle
        scan_once(indir, outdir, opts, state, report, settle=0.0)
        state.save(state_path)
        return
    report("info", tr("watching {path} (Ctrl+C to stop)", path=indir))
    while not should_stop():
        if scan_once(indir, outdir, opts, state, report, settle):
            state.save(state_path)
        time.sleep(interval)

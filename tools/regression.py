"""Regression check on a local corpus of real (anonymized) exams.

    python tools/regression.py record CORPUS --snapshots SNAPDIR   # store the current results
    python tools/regression.py check  CORPUS --snapshots SNAPDIR   # compare after a change

Every top-level file or folder in CORPUS is one entry (an exam). For each series found,
the snapshot stores the metadata tomolux derives (modality, kind, frames, shape, colour,
frame rate, spacing, window, masking status), exact hashes of the decoded values of the
first, middle and last frame, and the 8-bit rendering of those frames (default window,
burned-in text masked) as a small grayscale/RGB array. ``check`` reports any difference,
plus entries that became more than 50 % slower, and exits with status 1 on a regression.

Snapshots are derived from the exams and contain image data and their relative paths:
keep them next to the corpus, outside the repository, and never commit them.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import warnings
from pathlib import Path

import numpy as np

THUMB = 128  # longest side of the stored renderings
RENDER_TOLERANCE = 2  # grey levels (resampling or rounding changes up to this are ignored)
SLOWER = 1.5


def _thumb(img: np.ndarray) -> np.ndarray:
    from PIL import Image

    pil = Image.fromarray(img)
    pil.thumbnail((THUMB, THUMB), Image.Resampling.BILINEAR)
    return np.asarray(pil)


def _digest(arr: np.ndarray) -> str:
    a = np.ascontiguousarray(arr)
    return hashlib.sha256(str(a.dtype).encode() + str(a.shape).encode() + a.tobytes()).hexdigest()[:20]


def describe_entry(entry: Path) -> tuple[dict, dict[str, np.ndarray]]:
    """(metadata per series, renderings) for one exam."""
    from tomolux.loader import load
    from tomolux.render import render_frame, resolve_window

    t0 = time.perf_counter()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        series, other = load([entry])
    result: dict = {"series": {}, "other_files": len(other), "warnings": len(caught)}
    images: dict[str, np.ndarray] = {}
    for s in series:
        info: dict = {
            "modality": s.modality,
            "kind": s.kind,
            "frames": s.num_frames,
            "shape": list(s.shape),
            "color": s.is_color,
            "fps": round(s.fps, 3) if s.fps else None,
            "spacing": [round(float(v), 4) for v in s.spacing] if s.spacing else None,
            "pixel_aspect": round(float(s.pixel_aspect), 4) if s.pixel_aspect else None,
            "mask_status": s.mask_status,
            "invert": bool(s.invert),
        }
        if s.frames is not None:  # videos are streamed: metadata only
            frames = s.ensure_decoded()
            n = s.num_frames
            picks = sorted({0, n // 2, n - 1})
            info["values"] = {str(i): _digest(np.asarray(frames[i])) for i in picks}
            if not s.is_color:
                window = resolve_window(s, None)
                info["window"] = [round(float(v), 3) for v in window] if window else None
            for i in picks:
                images[f"{s.label}/{i}"] = _thumb(render_frame(s, i, mask=s.can_mask))
            info["rendered"] = [str(i) for i in picks]
        result["series"][s.label] = info
    result["seconds"] = round(time.perf_counter() - t0, 3)
    return result, images


def entries(corpus: Path) -> list[Path]:
    return sorted(p for p in corpus.iterdir() if not p.name.startswith("."))


def _key(corpus: Path, entry: Path) -> str:
    return entry.relative_to(corpus).as_posix()


def _file_id(key: str) -> str:
    return hashlib.sha1(key.encode()).hexdigest()[:16]


def record(corpus: Path, snapdir: Path) -> int:
    snapdir.mkdir(parents=True, exist_ok=True)
    index = {}
    for entry in entries(corpus):
        key = _key(corpus, entry)
        try:
            meta, images = describe_entry(entry)
        except Exception as exc:  # noqa: BLE001 - recorded as the expected outcome
            meta, images = {"error": f"{type(exc).__name__}: {exc}"}, {}
        fid = _file_id(key)
        index[key] = fid
        (snapdir / f"{fid}.json").write_text(json.dumps(meta, indent=1, sort_keys=True), encoding="utf-8")
        np.savez_compressed(snapdir / f"{fid}.npz", **{k.replace("/", "|"): v for k, v in images.items()})
        print(f"recorded {key}: {len(meta.get('series', {}))} series")
    (snapdir / "index.json").write_text(json.dumps(index, indent=1, sort_keys=True), encoding="utf-8")
    return 0


def compare(old: dict, new: dict, old_img: dict, new_img: dict) -> list[str]:
    problems: list[str] = []
    if "error" in old or "error" in new:
        if old.get("error") != new.get("error"):
            problems.append(f"outcome: {old.get('error', 'loaded')} -> {new.get('error', 'loaded')}")
        return problems
    for label in sorted(set(old["series"]) | set(new["series"])):
        a, b = old["series"].get(label), new["series"].get(label)
        if a is None or b is None:
            problems.append(f"{label}: series {'added' if a is None else 'missing'}")
            continue
        for field in sorted(set(a) | set(b)):
            if field != "rendered" and a.get(field) != b.get(field):
                problems.append(f"{label}: {field} {a.get(field)} -> {b.get(field)}")
        for i in b.get("rendered", []):
            k = f"{label}|{i}"
            if k not in old_img:
                continue
            x, y = old_img[k], new_img.get(k)
            if y is None or x.shape != y.shape:
                problems.append(f"{label}: rendering of frame {i} changed size")
                continue
            diff = int(np.max(np.abs(x.astype(np.int16) - y.astype(np.int16)))) if x.size else 0
            if diff > RENDER_TOLERANCE:
                share = float(np.mean(np.abs(x.astype(np.int16) - y.astype(np.int16)) > RENDER_TOLERANCE))
                problems.append(f"{label}: rendering of frame {i} differs (max {diff} levels, {share:.1%} of pixels)")
    if old["other_files"] != new["other_files"]:
        problems.append(f"unrecognised files {old['other_files']} -> {new['other_files']}")
    return problems


def check(corpus: Path, snapdir: Path) -> int:
    index = json.loads((snapdir / "index.json").read_text(encoding="utf-8"))
    regressions = 0
    seen = set()
    for entry in entries(corpus):
        key = _key(corpus, entry)
        seen.add(key)
        if key not in index:
            print(f"NEW      {key} (not in the snapshots; run record)")
            continue
        fid = index[key]
        old = json.loads((snapdir / f"{fid}.json").read_text(encoding="utf-8"))
        with np.load(snapdir / f"{fid}.npz") as z:
            old_img = {k: z[k] for k in z.files}
        try:
            new, images = describe_entry(entry)
        except Exception as exc:  # noqa: BLE001
            new, images = {"error": f"{type(exc).__name__}: {exc}"}, {}
        new_img = {k.replace("/", "|"): v for k, v in images.items()}
        problems = compare(old, new, old_img, new_img)
        slow = ""
        if old.get("seconds") and new.get("seconds") and new["seconds"] > max(0.5, old["seconds"] * SLOWER):
            slow = f" (slower: {old['seconds']:.2f}s -> {new['seconds']:.2f}s)"
        if problems:
            regressions += 1
            print(f"CHANGED  {key}{slow}")
            for p in problems:
                print(f"         - {p}")
        else:
            print(f"ok       {key}{slow}")
    for key in sorted(set(index) - seen):
        print(f"MISSING  {key} (in the snapshots, not in the corpus)")
    print(f"{len(seen)} entries, {regressions} changed")
    return 1 if regressions else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("action", choices=["record", "check"])
    ap.add_argument("corpus", type=Path)
    ap.add_argument("--snapshots", type=Path, required=True)
    args = ap.parse_args(argv)
    if args.snapshots.resolve().is_relative_to(Path(__file__).resolve().parents[1]):
        print("warning: snapshots inside the repository; do not commit them", file=sys.stderr)
    return record(args.corpus, args.snapshots) if args.action == "record" else check(args.corpus, args.snapshots)


if __name__ == "__main__":
    sys.exit(main())

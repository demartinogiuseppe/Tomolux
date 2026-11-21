"""Command line interface: ``medconv info|convert|anonymize``."""

from __future__ import annotations

import argparse
import os
import sys
import warnings
from pathlib import Path

from . import __version__
from .export import ALL_FORMATS, DEPTHS, export_series
from .video import VIDEO_CODECS
from .loader import collect_files, load
from .reformat import PLANES, available_planes, reformat
from .render import CT_PRESETS, WINDOW_MODES
from .security import printable


def _warn_fmt(message, category, filename, lineno, file=None, line=None):
    return f"warning: {printable(message)}\n"


warnings.formatwarning = _warn_fmt


def cmd_info(args) -> int:
    series, other = load(args.inputs, not args.no_recursive)
    for s in series:
        i = s.info
        rows, cols = s.shape
        print(f"{s.label}  [{s.kind}]  {i.get('format', 'DICOM')}")
        if s.modality:
            print(f"  modality      {s.modality}   {i.get('sop_class', '')}")
        if i.get("transfer_syntax"):
            print(f"  syntax        {i['transfer_syntax']}")
        extra = f", {i['photometric']}, {i['bits_stored']} bit" if i.get("photometric") else ""
        print(f"  size          {cols}x{rows}, {s.num_frames} frame(s){extra}")
        if s.spacing:
            print(f"  spacing mm    slice {s.spacing[0]:g}, row {s.spacing[1]:g}, col {s.spacing[2]:g}")
        if s.fps:
            print(f"  fps           {s.fps:.2f}")
        if s.default_window:
            print(f"  window        C={s.default_window[0]:g} W={s.default_window[1]:g}")
        if abs(s.pixel_aspect - 1) > 1e-3:
            print(f"  pixel aspect  {s.pixel_aspect:.3f}")
        if i.get("series_description"):
            print(f"  description   {printable(i['series_description'])}")
        print(f"  files         {len(s.source_files)}")
        if s.burned_in_risk:
            print("  note          may contain burned-in text (patient data in pixels)")
    if other:
        print(f"\n{len(other)} file(s) not recognised as supported medical images")
    if not series:
        print("no image series found", file=sys.stderr)
        return 1
    return 0


def _parse_window(text: str | None):
    if text is None:
        return None
    if "," in text:
        c, w = text.split(",", 1)
        return float(c), float(w)
    return text


def cmd_convert(args) -> int:
    series, other = load(args.inputs, not args.no_recursive)
    if not series:
        print("no image series found", file=sys.stderr)
        return 1
    window = _parse_window(args.window)
    if window is not None and not isinstance(window, tuple) and window not in WINDOW_MODES + tuple(CT_PRESETS):
        print(f"unknown window '{window}'", file=sys.stderr)
        return 2
    invert = True if args.invert else (False if args.no_invert else None)
    failures = 0
    burned: list[str] = []
    jobs = []
    for s in series:
        for plane in args.plane or ["acquired"]:
            if plane != "acquired" and plane not in available_planes(s):
                continue
            jobs.append(reformat(s, plane) if plane != "acquired" else s)
    for s in jobs:
        if isinstance(window, str) and window in CT_PRESETS and s.modality not in ("CT", ""):
            print(f"warning: {s.label}: preset '{window}' is meant for CT (HU), modality is {s.modality}", file=sys.stderr)
        notes: list[str] = []
        try:
            paths = export_series(
                s, args.output, args.format or ["auto"], window=window, invert=invert,
                scale=args.scale, fps=args.fps, fix_aspect=not args.no_aspect,
                depth=args.depth, video_codec=args.video_codec, notes=notes,
            )
        except Exception as exc:  # noqa: BLE001 - keep going with the other series
            failures += 1
            print(f"error: {s.label}: {printable(exc)}", file=sys.stderr)
            continue
        for n in notes:
            print(f"note: {printable(n)}", file=sys.stderr)
        summary = ", ".join(sorted({p.suffix[1:] for p in paths}))
        print(f"{s.label} [{s.kind}, {s.num_frames} frame(s)] -> {len(paths)} file(s) ({summary})")
        if s.burned_in_risk:
            burned.append(s.label)
    if burned:
        print(f"note: {len(burned)} series may contain burned-in text (patient data in the pixels); "
              "check before sharing", file=sys.stderr)
    if other and args.verbose:
        for p in other:
            print(f"skipped (unsupported): {printable(p)}", file=sys.stderr)
    return 1 if failures else 0


def cmd_view(args) -> int:
    try:
        from .gui.app import main as gui_main
    except ImportError as exc:
        print(f"the player needs PySide6: pip install 'medconv[gui]' ({exc})", file=sys.stderr)
        return 1
    return gui_main(["medconv"] + [str(p) for p in args.inputs])


def cmd_anonymize(args) -> int:
    from .anonymize import anonymize_file
    from .dicom import is_dicom

    files = [f for f in collect_files(args.inputs, not args.no_recursive) if is_dicom(f)]
    if not files:
        print("no DICOM files found", file=sys.stderr)
        return 1
    import secrets

    # random by default; MEDCONV_SALT avoids exposing the secret in shell history / process list
    salt = args.salt or os.environ.get("MEDCONV_SALT") or secrets.token_hex(16)
    warn = 0
    for n, src in enumerate(files, 1):
        dst = args.output / f"IM{n:05d}.dcm"
        try:
            if anonymize_file(src, dst, salt=salt):
                warn += 1
        except Exception as exc:  # noqa: BLE001
            print(f"error: {printable(src)}: {printable(exc)}", file=sys.stderr)
    print(f"{len(files)} file(s) written to {args.output}")
    if warn:
        print(f"note: {warn} file(s) may have burned-in text; pixel data was not modified", file=sys.stderr)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="medconv", description="Medical imaging viewer and converter.")
    p.add_argument("--version", action="version", version=f"medconv {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    def add_inputs(sp):
        sp.add_argument("inputs", nargs="+", type=Path, help="files or folders")
        sp.add_argument("--no-recursive", action="store_true", help="do not descend into subfolders")

    sp = sub.add_parser("info", help="list series found in the inputs")
    add_inputs(sp)
    sp.set_defaults(func=cmd_info)

    sp = sub.add_parser("convert", help="convert to PNG/JPEG/TIFF/MP4/GIF")
    add_inputs(sp)
    sp.add_argument("-o", "--output", type=Path, required=True, help="output folder")
    sp.add_argument("-f", "--format", action="append", choices=ALL_FORMATS,
                    help="output format, repeatable (default: auto)")
    sp.add_argument("-w", "--window",
                    help=f"dicom (default), auto, full, a CT preset ({', '.join(CT_PRESETS)}) or C,W")
    g = sp.add_mutually_exclusive_group()
    g.add_argument("--invert", action="store_true", help="force inverted grayscale")
    g.add_argument("--no-invert", action="store_true", help="ignore MONOCHROME1 inversion")
    sp.add_argument("--scale", type=float, default=1.0, help="resize factor (e.g. 4 for small NM images)")
    sp.add_argument("--fps", type=float, help="override frame rate for video output")
    sp.add_argument("-d", "--depth", choices=DEPTHS, default="8",
                    help="8: windowed 8-bit (default) · 16: windowed, 65536 levels · "
                         "full: original values, lossless 16-bit + JSON mapping · float: 32-bit float TIFF")
    sp.add_argument("--video-codec", choices=("auto",) + VIDEO_CODECS, default="auto",
                    help="auto (default: h264 for 8-bit, h265 10-bit for depth 16, ffv1 for full) · "
                         "h264 · h265 (10-bit MP4) · ffv1 (lossless MKV)")
    sp.add_argument("--no-aspect", action="store_true", help="do not correct non-square pixels")
    sp.add_argument("-p", "--plane", action="append", choices=PLANES,
                    help="reformat volumes (repeatable): acquired (default), axial, coronal, sagittal")
    sp.add_argument("-v", "--verbose", action="store_true")
    sp.set_defaults(func=cmd_convert)

    sp = sub.add_parser("view", help="open the desktop player (needs: pip install medconv[gui])")
    sp.add_argument("inputs", nargs="*", type=Path, help="files or folders to open")
    sp.set_defaults(func=cmd_view)

    sp = sub.add_parser("anonymize", help="write de-identified DICOM copies")
    add_inputs(sp)
    sp.add_argument("-o", "--output", type=Path, required=True, help="output folder")
    sp.add_argument("--salt", help="secret used to remap UIDs; reuse it to keep UIDs consistent across runs "
                                   "(default: random per run)")
    sp.set_defaults(func=cmd_anonymize)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())

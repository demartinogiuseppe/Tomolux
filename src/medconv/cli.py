"""Command line interface: ``medconv info|convert|view|anonymize``."""

from __future__ import annotations

import argparse
import os
import sys
import warnings
from pathlib import Path

from . import __version__
from .anonymize import DATE_MODES
from .colormaps import COLORMAPS
from .export import ALL_FORMATS, DEPTHS, ViewOptions, export_series
from .i18n import LANGUAGES, N_, env_language, set_language, tr
from .loader import collect_files, load
from .masking import AVAILABLE, UNAVAILABLE, normalize_rect, parse_rect
from .reformat import PLANES, available_planes, reformat
from .render import CT_PRESETS, WINDOW_MODES, Slab
from .security import printable
from .video import VIDEO_CODECS


def _warn_fmt(
    message: Warning | str, category: type[Warning], filename: str, lineno: int, line: str | None = None
) -> str:
    return tr("warning: {message}", message=printable(message)) + "\n"


warnings.formatwarning = _warn_fmt

# row names of `medconv info`, translated when printed
_INFO_ROWS = [
    N_("modality"),
    N_("syntax"),
    N_("size"),
    N_("spacing mm"),
    N_("fps"),
    N_("window"),
    N_("pixel aspect"),
    N_("description"),
    N_("files"),
    N_("burned-in"),
]


def cmd_info(args) -> int:
    series, other = load(args.inputs, not args.no_recursive)
    for s in series:
        i = s.info
        rows, cols = s.shape

        def row(name: str, value: object) -> None:
            print(f"  {tr(name):<14}{value}")

        print(f"{s.label}  [{s.kind}]  {i.get('format', 'DICOM')}")
        if s.modality:
            row("modality", f"{s.modality}   {i.get('sop_class', '')}")
        if i.get("transfer_syntax"):
            row("syntax", i["transfer_syntax"])
        extra = f", {i['photometric']}, {i['bits_stored']} bit" if i.get("photometric") else ""
        row("size", tr("{w}x{h}, {n} frame(s)", w=cols, h=rows, n=s.num_frames) + extra)
        if s.spacing:
            row("spacing mm", tr("slice {s:g}, row {r:g}, col {c:g}", s=s.spacing[0], r=s.spacing[1], c=s.spacing[2]))
        if s.fps:
            row("fps", f"{s.fps:.2f}")
        if s.default_window:
            row("window", f"C={s.default_window[0]:g} W={s.default_window[1]:g}")
        if abs(s.pixel_aspect - 1) > 1e-3:
            row("pixel aspect", f"{s.pixel_aspect:.3f}")
        if i.get("series_description"):
            row("description", printable(i["series_description"]))
        row("files", len(s.source_files))
        if s.mask_status == AVAILABLE:
            row("burned-in", tr("removable (ultrasound regions found)"))
        elif s.mask_status == UNAVAILABLE:
            row("burned-in", tr("may be present, cannot be removed automatically ({reason})", reason=tr(s.mask_reason)))
    if other:
        print("\n" + tr("{n} file(s) not recognised as supported medical images", n=len(other)))
    if not series:
        print(tr("no image series found"), file=sys.stderr)
        return 1
    return 0


def _slab(text: str):
    try:
        return Slab.parse(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def _rect(text: str):
    try:
        return parse_rect(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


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
        print(tr("no image series found"), file=sys.stderr)
        return 1
    window = _parse_window(args.window)
    if window is not None and not isinstance(window, tuple) and window not in WINDOW_MODES + tuple(CT_PRESETS):
        print(tr("unknown window '{name}'", name=window), file=sys.stderr)
        return 2
    invert = True if args.invert else (False if args.no_invert else None)
    anonymize = not args.no_anonymize
    manual = list(args.mask or [])
    failures = 0
    unmasked: list[str] = []
    if args.deface:  # before reformatting, so that coronal/sagittal views are defaced too
        from .deface import DefaceError, deface

        defaced = []
        for s in series:
            if s.modality in ("CT", "MR") and s.kind == "volume":
                try:
                    s = deface(s)
                except DefaceError as exc:
                    print(tr("warning: {label}: cannot deface ({reason})", label=s.label, reason=exc), file=sys.stderr)
            defaced.append(s)
        series = defaced
    jobs = []
    for s in series:
        for plane in args.plane or ["acquired"]:
            if plane != "acquired" and plane not in available_planes(s):
                continue
            jobs.append(reformat(s, plane) if plane != "acquired" else s)
    for s in jobs:
        if manual and s.plane == "acquired":
            rows, cols = s.shape
            for rect in manual:
                try:
                    s.hide_regions.append(normalize_rect(rect, (rows, cols)))
                except ValueError:
                    print(
                        tr("warning: {label}: mask {rect} is outside the image", label=s.label, rect=rect),
                        file=sys.stderr,
                    )
        if isinstance(window, str) and window in CT_PRESETS and s.modality not in ("CT", ""):
            print(
                tr(
                    "warning: {label}: preset '{preset}' is meant for CT (HU), modality is {modality}",
                    label=s.label,
                    preset=window,
                    modality=s.modality,
                ),
                file=sys.stderr,
            )
        notes: list[str] = []
        try:
            paths = export_series(
                s,
                args.output,
                args.format or ["auto"],
                window=window,
                invert=invert,
                scale=args.scale,
                fps=args.fps,
                fix_aspect=not args.no_aspect,
                depth=args.depth,
                annotations=args.annotate,
                view=ViewOptions(args.colormap, args.slab, args.overlays),
                sheet_tiles=args.sheet_tiles,
                video_codec=args.video_codec,
                notes=notes,
                anonymize=anonymize,
            )
        except Exception as exc:  # noqa: BLE001 - keep going with the other series
            failures += 1
            print(tr("error: {label}: {message}", label=s.label, message=printable(exc)), file=sys.stderr)
            continue
        for n in notes:
            print(tr("note: {message}", message=printable(n)), file=sys.stderr)
        summary = ", ".join(sorted({p.suffix[1:] for p in paths}))
        masked = tr(", burned-in text masked") if anonymize and s.can_mask else ""
        print(
            tr(
                "{label} [{kind}, {n} frame(s)] -> {files} file(s) ({summary})",
                label=s.label,
                kind=s.kind,
                n=s.num_frames,
                files=len(paths),
                summary=summary,
            )
            + masked
        )
        if s.burned_in_risk and not (anonymize and s.can_mask):
            unmasked.append(s.label)
    if unmasked:
        print(
            tr(
                "note: {n} series may contain burned-in text (patient data in the pixels); check before sharing",
                n=len(unmasked),
            ),
            file=sys.stderr,
        )
    if other and args.verbose:
        for p in other:
            print(tr("skipped (unsupported): {path}", path=printable(p)), file=sys.stderr)
    return 1 if failures else 0


def cmd_view(args) -> int:
    try:
        from .gui.app import main as gui_main
    except ImportError as exc:
        print(tr("the player needs PySide6: pip install 'medconv[gui]' ({error})", error=exc), file=sys.stderr)
        return 1
    return gui_main(["medconv"] + [str(p) for p in args.inputs], language=args.lang)


def cmd_tags(args) -> int:
    from .tags import filter_rows, read_tags

    try:
        rows = read_tags(args.file, reveal=args.show_patient_data)
    except Exception as exc:  # noqa: BLE001
        print(tr("error: {label}: {message}", label=printable(args.file), message=printable(exc)), file=sys.stderr)
        return 1
    for r in filter_rows(rows, args.search or ""):
        indent = "  " * r.depth
        print(printable(f"{indent}{r.tag:<12} {r.vr:<3} {r.name[:40]:<40} {r.value}"))
    if not args.show_patient_data:
        print(
            tr("(values that may identify a person are hidden; use --show-patient-data to see them)"), file=sys.stderr
        )
    return 0


def cmd_selftest(args) -> int:
    from .selftest import run

    return 0 if run(gui=args.gui) else 1


def cmd_anonymize(args) -> int:
    import secrets

    from .anonymize import LOG_NAME, MASKED, UNMASKED, AnonymizeOptions, anonymize_files
    from .dicom import is_dicom

    files = [f for f in collect_files(args.inputs, not args.no_recursive) if is_dicom(f)]
    if not files:
        print(tr("no DICOM files found"), file=sys.stderr)
        return 1
    # random by default; MEDCONV_SALT avoids exposing the secret in shell history / process list
    salt = args.salt or os.environ.get("MEDCONV_SALT") or secrets.token_hex(16)
    options = AnonymizeOptions(
        dates=args.dates,
        keep_descriptions=args.keep_descriptions,
        keep_characteristics=args.keep_characteristics,
        pseudonym=not args.no_pseudonym,
    )
    results = anonymize_files(
        files,
        args.output,
        salt,
        options,
        mask_pixels=not args.keep_pixels,
        extra_masks=list(args.mask or []),
        deface_volumes=args.deface,
        write_log=not args.no_log,
    )
    errors = [r for r in results if r.status == "error"]
    for r in errors:
        print(tr("error: {label}: {message}", label=r.output.name, message=r.error), file=sys.stderr)
    masked = sum(r.status == MASKED for r in results)
    unmasked = sum(r.status == UNMASKED for r in results)
    defaced = sum(r.defaced for r in results)
    print(tr("{n} file(s) written to {path}", n=len(results) - len(errors), path=args.output))
    if masked:
        print(tr("{n} ultrasound file(s): burned-in text removed from the pixels", n=masked))
    if defaced:
        print(tr("{n} file(s) defaced (experimental: check them visually)", n=defaced))
    elif args.deface:
        print(tr("note: no axial CT/MR head volume could be defaced"), file=sys.stderr)
    if unmasked:
        print(
            tr(
                "note: {n} file(s) may still contain burned-in text (no usable ultrasound regions); "
                "check them before sharing",
                n=unmasked,
            ),
            file=sys.stderr,
        )
    if not args.no_log:
        print(tr("log: {path}", path=args.output / LOG_NAME))
    return 1 if errors else 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="medconv", description=tr("Medical imaging viewer and converter."))
    p.add_argument("--version", action="version", version=f"medconv {__version__}")
    p.add_argument(
        "--lang", choices=sorted(LANGUAGES), help=tr("interface language (default: English, or MEDCONV_LANG)")
    )
    sub = p.add_subparsers(dest="command", required=True)

    def add_inputs(sp):
        sp.add_argument("inputs", nargs="+", type=Path, help=tr("files or folders"))
        sp.add_argument("--no-recursive", action="store_true", help=tr("do not descend into subfolders"))

    sp = sub.add_parser("info", help=tr("list series found in the inputs"))
    add_inputs(sp)
    sp.set_defaults(func=cmd_info)

    sp = sub.add_parser("convert", help=tr("convert to PNG/JPEG/TIFF/MP4/MKV/GIF"))
    add_inputs(sp)
    sp.add_argument("-o", "--output", type=Path, required=True, help=tr("output folder"))
    sp.add_argument(
        "-f", "--format", action="append", choices=ALL_FORMATS, help=tr("output format, repeatable (default: auto)")
    )
    sp.add_argument(
        "-w",
        "--window",
        help=tr("dicom (default), auto, full, a CT preset ({presets}) or C,W", presets=", ".join(CT_PRESETS)),
    )
    g = sp.add_mutually_exclusive_group()
    g.add_argument("--invert", action="store_true", help=tr("force inverted grayscale"))
    g.add_argument("--no-invert", action="store_true", help=tr("ignore MONOCHROME1 inversion"))
    sp.add_argument("--scale", type=float, default=1.0, help=tr("resize factor (e.g. 4 for small NM images)"))
    sp.add_argument("--fps", type=float, help=tr("override frame rate for video output"))
    sp.add_argument(
        "-d",
        "--depth",
        choices=DEPTHS,
        default="8",
        help=tr(
            "8: windowed 8-bit (default) · 16: windowed, 65536 levels · "
            "full: original values, lossless 16-bit + JSON mapping · float: 32-bit float TIFF"
        ),
    )
    sp.add_argument(
        "--video-codec",
        choices=("auto",) + VIDEO_CODECS,
        default="auto",
        help=tr(
            "auto (default: h264 for 8-bit, h265 10-bit for depth 16, ffv1 for full) · "
            "h264 · h265 (10-bit MP4) · ffv1 (lossless MKV)"
        ),
    )
    sp.add_argument("--no-aspect", action="store_true", help=tr("do not correct non-square pixels"))
    sp.add_argument(
        "-p",
        "--plane",
        action="append",
        choices=PLANES,
        help=tr("reformat volumes (repeatable): acquired (default), axial, coronal, sagittal"),
    )
    sp.add_argument(
        "--mask",
        action="append",
        type=_rect,
        metavar="X0,Y0,X1,Y1",
        help=tr("black out this rectangle (pixels, inclusive) in every image; repeatable"),
    )
    sp.add_argument("--colormap", choices=COLORMAPS, help=tr("colour map for grayscale images (8-bit output)"))
    sp.add_argument(
        "--slab",
        type=_slab,
        metavar="MODE:MM",
        help=tr("thick-slab projection of volumes: mip, minip or mean, with thickness in mm or 'all' (e.g. mip:10)"),
    )
    sp.add_argument("--overlays", action="store_true", help=tr("draw DICOM overlay graphics (they may contain text)"))
    sp.add_argument(
        "-a",
        "--annotate",
        action="store_true",
        help=tr("burn a scale bar and orientation letters into 8-bit images and videos"),
    )
    sp.add_argument(
        "--sheet-tiles",
        type=int,
        default=30,
        metavar="N",
        help=tr("frames on a contact sheet (formats 'sheet' and 'pdf'); default 30"),
    )
    sp.add_argument(
        "--deface",
        action="store_true",
        help=tr("remove the face from axial CT/MR head volumes (experimental; check the result)"),
    )
    sp.add_argument(
        "--no-anonymize", action="store_true", help=tr("keep burned-in text in ultrasound images (default: masked)")
    )
    sp.add_argument("-v", "--verbose", action="store_true", help=tr("list skipped files"))
    sp.set_defaults(func=cmd_convert)

    sp = sub.add_parser("view", help=tr("open the desktop player (needs: pip install medconv[gui])"))
    sp.add_argument("inputs", nargs="*", type=Path, help=tr("files or folders to open"))
    sp.set_defaults(func=cmd_view)

    sp = sub.add_parser("anonymize", help=tr("write de-identified DICOM copies"))
    add_inputs(sp)
    sp.add_argument("-o", "--output", type=Path, required=True, help=tr("output folder"))
    sp.add_argument(
        "--salt",
        help=tr(
            "secret used to remap UIDs; reuse it to keep UIDs consistent across runs "
            "(default: random per run, or MEDCONV_SALT)"
        ),
    )
    sp.add_argument(
        "--mask",
        action="append",
        type=_rect,
        metavar="X0,Y0,X1,Y1",
        help=tr("black out this rectangle (pixels, inclusive) in every image; repeatable"),
    )
    sp.add_argument(
        "--keep-pixels", action="store_true", help=tr("do not remove burned-in text from ultrasound pixel data")
    )
    sp.add_argument(
        "--dates",
        choices=DATE_MODES,
        default="remove",
        help=tr("remove dates (default), shift them by a secret per-patient offset keeping intervals, or keep them"),
    )
    sp.add_argument(
        "--keep-descriptions",
        action="store_true",
        help=tr("keep study/series descriptions and protocol names (free text)"),
    )
    sp.add_argument("--keep-characteristics", action="store_true", help=tr("keep patient age, sex, size and weight"))
    sp.add_argument(
        "--no-pseudonym", action="store_true", help=tr("use ANONYMOUS for every patient instead of a per-patient code")
    )
    sp.add_argument(
        "--deface",
        action="store_true",
        help=tr("remove the face from axial CT/MR head volumes (experimental; check the result)"),
    )
    sp.add_argument("--no-log", action="store_true", help=tr("do not write anonymization_log.csv"))
    sp.set_defaults(func=cmd_anonymize)
    sp = sub.add_parser("tags", help=tr("list the DICOM tags of a file (patient data hidden)"))
    sp.add_argument("file", type=Path, help=tr("DICOM file"))
    sp.add_argument("-s", "--search", help=tr("only tags whose name, number or value contain this text"))
    sp.add_argument(
        "--show-patient-data", action="store_true", help=tr("also show names, dates, IDs and other identifying values")
    )
    sp.set_defaults(func=cmd_tags)

    sp = sub.add_parser("selftest", help=tr("check that every component of this installation works"))
    sp.add_argument("--gui", action="store_true", help=tr("also test the desktop player"))
    sp.set_defaults(func=cmd_selftest)
    return p


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    # pick the language before building the parser, so --help is translated too
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--lang")
    known, _ = pre.parse_known_args(argv)
    set_language(known.lang or env_language())
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())

"""Command line interface: ``tomolux info|convert|view|anonymize``."""

from __future__ import annotations

import argparse
import os
import sys
import warnings
from pathlib import Path

from . import SUBTITLE, __version__
from .anonymize import DATE_MODES
from .colormaps import COLORMAPS
from .export import ALL_FORMATS, DEPTHS
from .i18n import LANGUAGES, N_, env_language, set_language, tr
from .loader import collect_files, load
from .masking import AVAILABLE, UNAVAILABLE, parse_rect
from .pipeline import convert_series, parse_window
from .profiles import ExportOptions, load_profile
from .reformat import PLANES
from .render import CT_PRESETS, Slab
from .security import printable
from .video import VIDEO_CODECS


def _warn_fmt(
    message: Warning | str, category: type[Warning], filename: str, lineno: int, line: str | None = None
) -> str:
    return tr("warning: {message}", message=printable(message)) + "\n"


warnings.formatwarning = _warn_fmt

# row names of `tomolux info`, translated when printed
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


def _report(level: str, message: str) -> None:
    print(message, file=sys.stdout if level == "info" else sys.stderr)


def options_from_args(args) -> ExportOptions:
    """Profile (if any) first, then every option given explicitly on the command line."""
    opts = load_profile(args.profile) if getattr(args, "profile", None) else ExportOptions()
    if args.format:
        opts.formats = list(args.format)
    for name in ("depth", "video_codec", "window", "scale", "fps", "colormap", "slab", "sheet_tiles"):
        value = getattr(args, name)
        if value is not None:
            setattr(opts, name, value)
    if args.invert:
        opts.invert = True
    if args.no_invert:
        opts.invert = False
    if args.no_aspect:
        opts.fix_aspect = False
    if args.plane:
        opts.planes = list(args.plane)
    if args.mask:
        opts.masks = list(opts.masks) + [tuple(m) for m in args.mask]
    for flag in ("overlays", "annotate", "deface"):
        if getattr(args, flag):
            setattr(opts, flag, True)
    if args.no_anonymize:
        opts.anonymize = False
    opts.validate()
    return opts


def cmd_convert(args) -> int:
    try:
        opts = options_from_args(args)
        parse_window(opts.window)
    except KeyError as exc:
        print(tr("unknown profile '{name}'", name=exc.args[0]), file=sys.stderr)
        return 2
    except ValueError as exc:
        print(printable(exc), file=sys.stderr)
        return 2
    series, other = load(args.inputs, not args.no_recursive)
    if not series:
        print(tr("no image series found"), file=sys.stderr)
        return 1
    result = convert_series(series, args.output, opts, _report)
    if other and args.verbose:
        for p in other:
            print(tr("skipped (unsupported): {path}", path=printable(p)), file=sys.stderr)
    return 1 if result.failures else 0


def cmd_watch(args) -> int:
    from .watch import watch

    try:
        opts = options_from_args(args)
    except KeyError as exc:
        print(tr("unknown profile '{name}'", name=exc.args[0]), file=sys.stderr)
        return 2
    except ValueError as exc:
        print(printable(exc), file=sys.stderr)
        return 2
    if not args.input.is_dir():
        print(tr("not a folder: {path}", path=printable(args.input)), file=sys.stderr)
        return 2
    try:
        watch(args.input, args.output, opts, _report, interval=args.interval, settle=args.settle, once=args.once)
    except KeyboardInterrupt:
        print(tr("stopped"), file=sys.stderr)
    return 0


def cmd_profiles(args) -> int:
    import json

    from .profiles import all_profiles, delete_profile, save_profile

    if args.action == "list":
        for name, (desc, _opts, builtin) in sorted(all_profiles().items()):
            kind = tr("built-in") if builtin else tr("yours")
            print(f"{name:<16} [{kind}] {tr(desc) if desc else ''}")
        return 0
    if not args.name:
        print(tr("a profile name is required"), file=sys.stderr)
        return 2
    try:
        if args.action == "show":
            print(json.dumps(load_profile(args.name).to_dict(), indent=2))
        elif args.action == "save":
            path = save_profile(args.name, options_from_args(args))
            print(tr("profile saved: {path}", path=path))
        elif args.action == "delete" and not delete_profile(args.name):
            print(tr("unknown profile '{name}'", name=args.name), file=sys.stderr)
            return 1
    except KeyError:
        print(tr("unknown profile '{name}'", name=args.name), file=sys.stderr)
        return 1
    except ValueError as exc:
        print(printable(exc), file=sys.stderr)
        return 2
    return 0


def cmd_view(args) -> int:
    try:
        from .gui.app import main as gui_main
    except ImportError as exc:
        print(tr("the player needs PySide6: pip install 'tomolux[gui]' ({error})", error=exc), file=sys.stderr)
        return 1
    return gui_main(["tomolux"] + [str(p) for p in args.inputs], language=args.lang)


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
    # random by default; TOMOLUX_SALT avoids exposing the secret in shell history / process list
    salt = args.salt or os.environ.get("TOMOLUX_SALT") or secrets.token_hex(16)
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


def _slab_text(text: str) -> str:
    _slab(text)  # validate
    return text


def add_export_options(sp) -> None:
    """Export options shared by convert, watch and 'profiles save' (None = not given)."""
    sp.add_argument("--profile", help=tr("start from this export profile ('tomolux profiles list')"))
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
    sp.add_argument(
        "--scale",
        type=float,
        help=tr("resize factor; default: images under 256 pixels (PET, NM) are enlarged, 1 keeps the original size"),
    )
    sp.add_argument("--fps", type=float, help=tr("override frame rate for video output"))
    sp.add_argument(
        "-d",
        "--depth",
        choices=DEPTHS,
        help=tr(
            "8: windowed 8-bit (default) · 16: windowed, 65536 levels · "
            "full: original values, lossless 16-bit + JSON mapping · float: 32-bit float TIFF"
        ),
    )
    sp.add_argument(
        "--video-codec",
        choices=("auto",) + VIDEO_CODECS,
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
        type=_slab_text,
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


def cmd_terms(_args) -> int:
    from .terms import terms_text

    print(terms_text())
    return 0


def short_terms() -> str:
    return tr("Not a medical device, not for diagnostic use. Provided as is, without warranty: see 'tomolux terms'.")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="tomolux",
        description="Tomolux - " + tr("medical image viewer and converter"),
        epilog=short_terms(),
    )
    p.add_argument(
        "--version",
        action="version",
        version=f"Tomolux {__version__} - {SUBTITLE}\n" + short_terms(),
    )
    p.add_argument(
        "--lang", choices=sorted(LANGUAGES), help=tr("interface language (default: English, or TOMOLUX_LANG)")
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
    add_export_options(sp)
    sp.add_argument("-v", "--verbose", action="store_true", help=tr("list skipped files"))
    sp.set_defaults(func=cmd_convert)

    sp = sub.add_parser("watch", help=tr("convert new exams arriving in a folder, automatically"))
    sp.add_argument("input", type=Path, help=tr("folder to watch"))
    sp.add_argument("-o", "--output", type=Path, required=True, help=tr("output folder"))
    add_export_options(sp)
    sp.add_argument("--interval", type=float, default=5.0, help=tr("seconds between checks (default 5)"))
    sp.add_argument(
        "--settle",
        type=float,
        default=10.0,
        help=tr("seconds a new file must stay unchanged before it is converted (default 10)"),
    )
    sp.add_argument("--once", action="store_true", help=tr("convert what is there now and exit"))
    sp.set_defaults(func=cmd_watch)

    sp = sub.add_parser("profiles", help=tr("list, show, save or delete export profiles"))
    sp.add_argument("action", choices=("list", "show", "save", "delete"))
    sp.add_argument("name", nargs="?", help=tr("profile name"))
    add_export_options(sp)
    sp.set_defaults(func=cmd_profiles)

    sp = sub.add_parser("view", help=tr("open the desktop player (needs: pip install tomolux[gui])"))
    sp.add_argument("inputs", nargs="*", type=Path, help=tr("files or folders to open"))
    sp.set_defaults(func=cmd_view)

    sp = sub.add_parser("anonymize", help=tr("write de-identified DICOM copies"))
    add_inputs(sp)
    sp.add_argument("-o", "--output", type=Path, required=True, help=tr("output folder"))
    sp.add_argument(
        "--salt",
        help=tr(
            "secret used to remap UIDs; reuse it to keep UIDs consistent across runs "
            "(default: random per run, or TOMOLUX_SALT)"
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

    sp = sub.add_parser("terms", help=tr("show the terms of use (not a medical device, no warranty)"))
    sp.set_defaults(func=cmd_terms)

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

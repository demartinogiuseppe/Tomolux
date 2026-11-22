"""Convert loaded series with a set of ExportOptions (shared by ``convert`` and ``watch``)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .export import ViewOptions, export_series
from .i18n import tr
from .masking import normalize_rect
from .model import Series
from .profiles import ExportOptions
from .reformat import available_planes, reformat
from .render import CT_PRESETS, WINDOW_MODES, Slab
from .security import printable

Report = Callable[[str, str], None]  # (level: "info" | "note" | "warning" | "error", message)


@dataclass
class ConversionResult:
    written: list[Path] = field(default_factory=list)
    failures: int = 0
    unmasked: list[str] = field(default_factory=list)


def parse_window(text: str | None):
    if text is None:
        return None
    if "," in text:
        c, w = text.split(",", 1)
        return float(c), float(w)
    if text not in WINDOW_MODES + tuple(CT_PRESETS):
        raise ValueError(tr("unknown window '{name}'", name=text))
    return text


def convert_series(series: list[Series], outdir: Path, opts: ExportOptions, report: Report) -> ConversionResult:
    result = ConversionResult()
    window = parse_window(opts.window)
    slab = Slab.parse(opts.slab) if opts.slab else None
    view = ViewOptions(opts.colormap, slab, opts.overlays)

    if opts.deface:  # before reformatting, so that coronal/sagittal views are defaced too
        from .deface import DefaceError, deface

        defaced = []
        for s in series:
            if s.modality in ("CT", "MR") and s.kind == "volume":
                try:
                    s = deface(s)
                except DefaceError as exc:
                    report("warning", tr("warning: {label}: cannot deface ({reason})", label=s.label, reason=exc))
            defaced.append(s)
        series = defaced

    jobs: list[Series] = []
    for s in series:
        for plane in opts.planes or ["acquired"]:
            if plane != "acquired" and plane not in available_planes(s):
                continue
            jobs.append(reformat(s, plane) if plane != "acquired" else s)

    for s in jobs:
        if opts.masks and s.plane == "acquired":
            for rect in opts.masks:
                try:
                    s.hide_regions.append(normalize_rect(tuple(rect), s.shape))  # type: ignore[arg-type]
                except ValueError:
                    report(
                        "warning",
                        tr("warning: {label}: mask {rect} is outside the image", label=s.label, rect=tuple(rect)),
                    )
        if isinstance(window, str) and window in CT_PRESETS and s.modality not in ("CT", ""):
            report(
                "warning",
                tr(
                    "warning: {label}: preset '{preset}' is meant for CT (HU), modality is {modality}",
                    label=s.label,
                    preset=window,
                    modality=s.modality,
                ),
            )
        notes: list[str] = []
        try:
            paths = export_series(
                s,
                outdir,
                opts.formats or ["auto"],
                window=window,
                invert=opts.invert,
                scale=opts.scale,
                fps=opts.fps,
                fix_aspect=opts.fix_aspect,
                depth=opts.depth,
                annotations=opts.annotate,
                view=view,
                sheet_tiles=opts.sheet_tiles,
                video_codec=opts.video_codec,
                notes=notes,
                anonymize=opts.anonymize,
            )
        except Exception as exc:  # noqa: BLE001 - keep going with the other series
            result.failures += 1
            report("error", tr("error: {label}: {message}", label=s.label, message=printable(exc)))
            continue
        result.written += paths
        for n in notes:
            report("note", tr("note: {message}", message=printable(n)))
        summary = ", ".join(sorted({p.suffix[1:] for p in paths}))
        masked = tr(", burned-in text masked") if opts.anonymize and s.can_mask else ""
        report(
            "info",
            tr(
                "{label} [{kind}, {n} frame(s)] -> {files} file(s) ({summary})",
                label=s.label,
                kind=s.kind,
                n=s.num_frames,
                files=len(paths),
                summary=summary,
            )
            + masked,
        )
        if s.burned_in_risk and not (opts.anonymize and s.can_mask):
            result.unmasked.append(s.label)
    if result.unmasked:
        report(
            "note",
            tr(
                "note: {n} series may contain burned-in text (patient data in the pixels); check before sharing",
                n=len(result.unmasked),
            ),
        )
    return result

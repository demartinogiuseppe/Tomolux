"""Write series to standard image/video formats."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image

from . import __version__
from .annotate import annotate, orientation_labels, output_mm_per_px
from .dicom_out import write_secondary_capture
from .i18n import tr
from .lazy import frame_min_max
from .masking import UNAVAILABLE, mask_pixels
from .model import Series
from .render import Slab, encode_full_range, full_range_encoding, project, render_frame, resolve_window, to_pil
from .security import output_path, safe_name
from .sheets import contact_sheet
from .video import CODEC_EXT, VideoWriter, iter_video_frames, transcode_to_mp4
from .volume_export import VOLUME_FORMATS, write_volume

IMAGE_FORMATS = {"png": "PNG", "jpg": "JPEG", "tiff": "TIFF"}
VIDEO_FORMATS = {"mp4", "mkv", "gif"}
SHEET_FORMATS = {"sheet", "pdf"}  # contact sheet as PNG / multi-page PDF
DICOM_FORMATS = {"dcm"}  # Secondary Capture
ALL_FORMATS = (
    tuple(IMAGE_FORMATS)
    + tuple(sorted(VIDEO_FORMATS))
    + tuple(sorted(SHEET_FORMATS))
    + ("dcm",)
    + tuple(VOLUME_FORMATS)  # original values with geometry, whatever the depth
    + ("auto",)
)
DEPTHS = ("8", "16", "full", "float")
EIGHT_BIT_ONLY = {"jpg", "gif", "sheet", "pdf"}

DEFAULT_FPS = {"cine": 15.0, "video": 25.0, "volume": 10.0, "image": 1.0, "stills": 1.0}


def auto_formats(series: Series, depth: str = "8") -> list[str]:
    if depth == "float":
        return ["tiff"]
    video = "mkv" if depth == "full" else "mp4"
    if series.kind in ("image", "stills"):
        return ["png"]  # stills: one PNG per image, never a video
    if series.kind in ("cine", "video"):
        return [video]
    return ["png", video]  # volume: slices + a scroll-through clip


@dataclass
class ExportPlan:
    formats: list[str]
    depth: str
    codec: str
    notes: list[str] = field(default_factory=list)
    eight_bit: list[str] = field(default_factory=list)  # 8-bit-only formats, written at depth 8 alongside


AUTO_SCALE_BELOW = 256  # images smaller than this (longest side, pixels) are enlarged ...
AUTO_SCALE_TARGET = 512  # ... by a whole factor to at least this size


def auto_scale(series: Series, depth: str = "8", fix_aspect: bool = True) -> float:
    """Default resize factor: small images (PET, NM, ...) are enlarged for viewing.

    Only for windowed output (depth 8/16); exact depths keep the original pixels. The size
    considered is the output one, after the aspect correction (e.g. a coronal PET reformat
    of 307 x 128 pixels with 2.5 mm slices and 5.3 mm pixels is 145 x 128 on screen).
    """
    if depth not in ("8", "16"):
        return 1.0
    h, w = series.shape
    if fix_aspect:
        h = round(h * series.pixel_aspect)
    longest = max(h, w)
    if longest <= 0 or longest >= AUTO_SCALE_BELOW:
        return 1.0
    return float(-(-AUTO_SCALE_TARGET // longest))


def plan_export(series: Series, formats: list[str], depth: str = "8", codec: str = "auto") -> ExportPlan:
    """Check format/depth/codec combinations and resolve 'auto' choices.

    - depth ``8``: windowed 8-bit, every format.
    - depth ``16``: windowed, 65536 levels (PNG/TIFF 16-bit; video as 10-bit HEVC or 16-bit FFV1).
    - depth ``full``: original values, lossless 16-bit (PNG/TIFF/FFV1) + a JSON with the value mapping.
    - depth ``float``: original values as 32-bit float TIFF.
    Volume formats (NIfTI, NRRD, ...) always hold the original values and are not planned here.
    Colour series and decoded videos are 8-bit by nature and are exported at depth 8.
    """
    if depth not in DEPTHS:
        raise ValueError(f"unknown depth '{depth}', use one of {', '.join(DEPTHS)}")
    formats = [f for f in formats if f not in VOLUME_FORMATS]  # written apart, with original values
    if not formats:
        return ExportPlan([], depth, "h264")
    notes: list[str] = []
    if depth != "8" and (series.is_color or series.kind == "video"):
        notes.append(tr("{label}: colour/video data is 8-bit; exported at depth 8", label=series.label))
        depth = "8"
    fmts: list[str] = []
    for f in formats:
        for g in auto_formats(series, depth) if f == "auto" else [f]:
            if g not in fmts:
                fmts.append(g)
    if series.num_frames == 1 and any(f in VIDEO_FORMATS for f in fmts):
        # a one-frame video is useless (and huge for radiographs): keep the image formats only
        fmts = [f for f in fmts if f not in VIDEO_FORMATS] or ["tiff" if depth == "float" else "png"]
        notes.append(tr("{label}: single image, video formats skipped", label=series.label))
    eight_bit: list[str] = []
    if depth != "8":
        eight_bit = [f for f in fmts if f in EIGHT_BIT_ONLY]
        if eight_bit:
            notes.append(
                tr(
                    "{label}: {formats} can only hold 8 bits; written at depth 8",
                    label=series.label,
                    formats=", ".join(eight_bit).upper(),
                )
            )
            fmts = [f for f in fmts if f not in EIGHT_BIT_ONLY]
            if not fmts:  # nothing left at the requested depth
                return ExportPlan(eight_bit, "8", "h264", notes)
    if depth == "float" and any(f != "tiff" for f in fmts):
        raise ValueError(tr("depth 'float' is only available as TIFF"))

    if codec == "auto":
        codec = {"8": "h264", "16": "h265", "full": "ffv1"}.get(depth, "h264")
        if "mkv" in fmts:
            codec = "ffv1"
    if "mkv" in fmts and codec != "ffv1":
        raise ValueError(tr("MKV output uses the lossless ffv1 codec; choose --video-codec ffv1 or auto"))
    if "mp4" in fmts and codec == "ffv1":
        raise ValueError(tr("ffv1 is stored in MKV; use format 'mkv' instead of 'mp4'"))
    if depth != "8" and codec == "h264" and any(f in ("mp4", "mkv") for f in fmts):
        raise ValueError(tr("H.264 is 8-bit; use --video-codec h265 (10-bit) or ffv1/mkv (lossless 16-bit)"))
    if depth == "full" and "mp4" in fmts:
        notes.append(tr("{label}: MP4 (HEVC 10-bit) is lossy; use MKV for lossless video", label=series.label))
    return ExportPlan(fmts, depth, codec, notes, eight_bit)


def export_series(
    series: Series,
    outdir: Path,
    formats: list[str],
    window: str | tuple[float, float] | None = None,
    invert: bool | None = None,
    scale: float | None = 1.0,  # None: auto_scale()
    fps: float | None = None,
    fix_aspect: bool = True,
    depth: str = "8",
    video_codec: str = "auto",
    notes: list[str] | None = None,
    anonymize: bool = True,
    annotations: bool = False,
    sheet_tiles: int = 30,
    view: ViewOptions | None = None,
) -> list[Path]:
    """Export ``series`` into ``outdir``; returns written paths. See ``plan_export`` for depths.

    ``anonymize`` (default on): black out burned-in text (ultrasound regions, manual masks).
    Exported files never carry DICOM metadata either way.
    ``annotations``: burn a scale bar and orientation letters into 8-bit images and videos.
    ``sheet``/``pdf`` formats write a contact sheet of up to ``sheet_tiles`` frames.
    """
    volume_fmts = [f for f in formats if f in VOLUME_FORMATS]
    formats = [f for f in formats if f not in VOLUME_FORMATS]
    mask = anonymize and series.can_mask
    written: list[Path] = []
    if volume_fmts:
        outdir.mkdir(parents=True, exist_ok=True)
        for fmt in volume_fmts:
            written += write_volume(series, outdir, safe_name(series.label), fmt, mask, notes)
        if not formats:
            return written
    plan = plan_export(series, formats, depth, video_codec)
    if notes is not None:
        notes.extend(plan.notes)
        if anonymize and series.mask_status == UNAVAILABLE and not series.hide_regions:
            notes.append(
                tr(
                    "{label}: burned-in text could not be removed automatically ({reason}); "
                    "check the images before sharing",
                    label=series.label,
                    reason=tr(series.mask_reason),
                )
            )
    outdir.mkdir(parents=True, exist_ok=True)
    fmts, depth = list(plan.formats), plan.depth

    if plan.eight_bit and plan.eight_bit != fmts:
        written += export_series(
            series,
            outdir,
            plan.eight_bit,
            window,
            invert,
            scale,
            fps,
            fix_aspect,
            "8",
            "auto",
            None,
            anonymize,
            annotations,
            sheet_tiles,
            view,
        )
    if scale is None:
        scale = auto_scale(series, depth, fix_aspect)
        if scale != 1.0 and notes is not None:
            notes.append(
                tr(
                    "{label}: small images enlarged {factor}x (--scale 1 keeps the original size)",
                    label=series.label,
                    factor=int(scale),
                )
            )
    rate = fps or series.fps or DEFAULT_FPS[series.kind]
    label = safe_name(series.label)

    # Encapsulated video straight to MP4: transcode the bitstream, no decode round-trip.
    if (
        series.kind == "video"
        and "mp4" in fmts
        and plan.codec == "h264"
        and series.video_file is not None
        and scale == 1.0
        and fps is None
        and not mask
    ):
        dst = output_path(outdir, f"{label}.mp4")
        transcode_to_mp4(series.video_file, dst)
        written.append(dst)
        fmts.remove("mp4")
        if not fmts:
            return written

    sheet_fmts = [f for f in fmts if f in SHEET_FORMATS]
    if sheet_fmts:
        v = view or ViewOptions()
        written += contact_sheet(
            series,
            outdir,
            label,
            sheet_fmts,
            window,
            invert,
            mask,
            sheet_tiles,
            orientation=annotations,
            colormap=v.colormap,
            slab=v.slab,
            overlays=v.overlays,
        )
        fmts = [f for f in fmts if f not in SHEET_FORMATS]
        if not fmts:
            return written

    exact = depth in ("full", "float")
    if exact and (abs(scale - 1.0) > 1e-3 or (fix_aspect and abs(series.pixel_aspect - 1.0) > 1e-3)):
        scale, fix_aspect = 1.0, False
        if notes is not None:
            notes.append(
                tr(
                    "{label}: depth {depth} keeps original pixels (no resize); spacing is in the JSON sidecar",
                    label=series.label,
                    depth=depth,
                )
            )

    view = view or ViewOptions()
    if view.colormap not in (None, "gray") and depth != "8" and notes is not None:
        notes.append(tr("{label}: colour maps are only applied to 8-bit output", label=series.label))
    images, mapping = _iter_images(series, window, invert, scale, fix_aspect, depth, mask, view)
    if annotations:
        if depth == "8":
            images = _annotated(images, output_mm_per_px(series, scale, fix_aspect), orientation_labels(series))
        elif notes is not None:
            notes.append(tr("{label}: annotations are only added to 8-bit output", label=series.label))
    sinks = [
        _DicomSink(
            output_path(outdir, f"{label}.dcm"),
            series,
            anonymize=anonymize,
            rescale=_rescale(mapping) if depth == "full" else None,
            fps=rate if series.num_frames > 1 and series.kind in ("cine", "video") else None,
            spacing=_output_spacing(series, scale, fix_aspect),
            description=_describe(series, depth, view, window, mask),
            burned_in=series.burned_in_risk and not mask,
        )
        if fmt == "dcm"
        else _make_sink(fmt, outdir, label, rate, plan.codec, depth)
        for fmt in fmts
    ]
    count = 0
    for im in images:
        count += 1
        for sink in sinks:
            sink.add(im)
    for sink in sinks:
        written += sink.close(count)
    if depth != "8" and written:
        written.append(_write_sidecar(series, outdir, label, depth, mapping, rate, scale, fix_aspect))
    return written


def _annotated(images, mm_per_px, labels):
    for im in images:
        yield annotate(im, mm_per_px, labels)


def _iter_images(
    series: Series,
    window,
    invert,
    scale: float,
    fix_aspect: bool,
    depth: str = "8",
    mask: bool = False,
    view: ViewOptions | None = None,
):
    """(frames generator, value mapping). Video is streamed from disk.

    Masking happens before any resampling, on the original pixel grid of the regions.
    """
    view = view or ViewOptions()

    def masked(arr, fill=0):
        return mask_pixels(arr, series.keep_regions, series.hide_regions, fill) if mask else arr

    if series.frames is None and series.video_file is not None:
        gen = (to_pil(masked(f), series.pixel_aspect, scale, fix_aspect) for f in iter_video_frames(series.video_file))
        return gen, {}
    frames = series.ensure_decoded()
    slab = view.slab if view.slab is not None and not series.is_color else None
    indices = view.indices(series)

    def data(i: int):
        return project(series, i, slab) if slab is not None else frames[i]

    projection = {"projection": slab.mode, "slab_mm": slab.thickness_mm or "all"} if slab else {}
    if depth == "full":
        slope, intercept = full_range_encoding(series)
        mapping: dict[str, object] = {
            "encoding": "value = pixel * slope + intercept",
            "slope": slope,
            "intercept": intercept,
            "lossless": slope == 1.0 and (slab is None or slab.mode != "mean"),
            **projection,
        }
        gen = (
            to_pil(masked(encode_full_range(data(i), slope, intercept)), series.pixel_aspect, scale, fix_aspect)
            for i in indices
        )
        if mask:
            mapping["burned_in_text_masked"] = True
        return gen, mapping
    if depth == "float":
        low = frame_min_max(series.frames)[0]
        gen = (Image.fromarray(np.ascontiguousarray(masked(data(i), low), dtype=np.float32)) for i in indices)
        return gen, {
            "encoding": "value = pixel (32-bit float, original units)",
            "slope": 1.0,
            "intercept": 0.0,
            "lossless": slab is None or slab.mode != "mean",
            **projection,
        }
    win = resolve_window(series, window)
    bits = 16 if depth == "16" else 8
    mapping = dict(projection)
    if bits == 16 and win is not None:
        c, w = win
        mapping.update(
            {
                "encoding": "windowed: pixel 0 = value <= C-W/2, 65535 = value >= C+W/2",
                "window_center": c,
                "window_width": w,
            }
        )
    gen = (
        to_pil(
            render_frame(
                series, i, win, invert, depth=bits, mask=mask, colormap=view.colormap, slab=slab, overlays=view.overlays
            ),
            series.pixel_aspect,
            scale,
            fix_aspect,
        )
        for i in indices
    )
    return gen, mapping


@dataclass
class ViewOptions:
    """Display options that exports can reproduce: colour map, slab projection, overlays."""

    colormap: str | None = None
    slab: Slab | None = None
    overlays: bool = False

    def indices(self, series: Series) -> list[int]:
        """A whole-volume projection is a single image (taken at the middle slice)."""
        if self.slab is not None and self.slab.thickness_mm is None and not series.is_color:
            return [series.num_frames // 2]
        return list(range(series.num_frames))


def _write_sidecar(
    series: Series, outdir: Path, label: str, depth: str, mapping: dict, rate: float, scale: float, fix_aspect: bool
) -> Path:
    """Technical description of the exported values. Contains no patient data."""
    info = {
        "generator": f"Tomolux {__version__}",
        "series": label,
        "modality": series.modality or None,
        "kind": series.kind,
        "plane": series.plane,
        "frames": series.num_frames,
        "depth": depth,
        "bits_per_pixel": 32 if depth == "float" else 16,
        "units": "HU" if series.modality == "CT" else None,
        **mapping,
        "display_inverted": bool(series.invert) if depth in ("full", "float") else None,
        "spacing_mm": {"slice": series.spacing[0], "row": series.spacing[1], "column": series.spacing[2]}
        if series.spacing
        else None,
        "resampled": bool(abs(scale - 1) > 1e-3 or (fix_aspect and abs(series.pixel_aspect - 1) > 1e-3)),
        "frame_rate": rate if series.num_frames > 1 else None,
        "stored_window": list(series.default_window) if series.default_window else None,
        "note": "Not for diagnostic use.",
    }
    dst = output_path(outdir, f"{label}.json")
    dst.write_text(json.dumps({k: v for k, v in info.items() if v is not None}, indent=2))
    return dst


class _ImageSink:
    def __init__(self, outdir: Path, label: str, fmt: str):
        self.outdir, self.label, self.fmt = outdir, label, fmt
        self.paths: list[Path] = []
        self.folder = output_path(outdir, label)

    def add(self, im: Image.Image) -> None:
        # Write into a sub-folder; a single frame is moved up on close().
        self.folder.mkdir(parents=True, exist_ok=True)
        dst = self.folder / f"{self.label}_{len(self.paths) + 1:05d}.{self.fmt}"
        im.save(dst, IMAGE_FORMATS[self.fmt], **({"quality": 95} if self.fmt == "jpg" else {}))
        self.paths.append(dst)

    def close(self, count: int) -> list[Path]:
        if len(self.paths) == 1:
            single = output_path(self.outdir, f"{self.label}.{self.fmt}")
            self.paths[0].replace(single)
            try:
                self.folder.rmdir()
            except OSError:
                pass
            return [single]
        width = max(4, len(str(len(self.paths))))
        final = []
        for i, p in enumerate(self.paths, 1):
            q = p.with_name(f"{self.label}_{i:0{width}d}.{self.fmt}")
            if q != p:
                p.replace(q)
            final.append(q)
        return final


class _VideoSink:
    def __init__(self, dst: Path, fps: float, codec: str, sixteen: bool):
        self.dst, self.fps, self.codec, self.sixteen = dst, fps, codec, sixteen
        self.writer: VideoWriter | None = None

    def add(self, im: Image.Image) -> None:
        arr = np.asarray(im)
        if self.writer is None:
            self.writer = VideoWriter(self.dst, arr.shape[1], arr.shape[0], self.fps, self.codec, self.sixteen)
        self.writer.add(arr)

    def close(self, count: int) -> list[Path]:
        if self.writer is None:
            return []
        self.writer.close()
        return [self.dst]


class _GifSink:
    def __init__(self, dst: Path, fps: float):
        self.dst, self.fps = dst, fps
        self.frames: list[Image.Image] = []

    def add(self, im: Image.Image) -> None:
        self.frames.append(im if im.mode in ("L", "RGB") else im.convert("RGB"))

    def close(self, count: int) -> list[Path]:
        if not self.frames:
            return []
        self.frames[0].save(
            self.dst,
            save_all=True,
            append_images=self.frames[1:],
            duration=max(20, round(1000.0 / self.fps)),
            loop=0,
            optimize=False,
        )
        return [self.dst]


def _rescale(mapping: dict) -> tuple[float, float]:
    return float(mapping["slope"]), float(mapping["intercept"])


def _output_spacing(series: Series, scale: float, fix_aspect: bool) -> tuple[float, float] | None:
    """(row, column) pixel size of the exported image in mm."""
    if not series.spacing or scale <= 0:
        return None
    col = series.spacing[2] / scale
    row = col if fix_aspect else series.spacing[1] / scale
    return row, col


def _describe(series: Series, depth: str, view: ViewOptions | None, window, mask: bool) -> str:
    parts = [series.plane, f"depth {depth}"]
    if view and view.slab:
        parts.append(f"{view.slab.mode} {view.slab.thickness_mm or 'all'}")
    if view and view.colormap not in (None, "gray"):
        parts.append(f"colormap {view.colormap}")
    if isinstance(window, tuple):
        parts.append(f"window {window[0]:g}/{window[1]:g}")
    elif window:
        parts.append(f"window {window}")
    if mask:
        parts.append("burned-in text masked")
    return ", ".join(parts)


class _DicomSink:
    """Collects frames and writes one Secondary Capture file."""

    def __init__(self, dst: Path, series: Series, **context):
        self.dst, self.series, self.context = dst, series, context
        self.frames: list[np.ndarray] = []

    def add(self, im: Image.Image) -> None:
        if im.mode not in ("L", "RGB", "I;16"):
            im = im.convert("RGB")
        self.frames.append(np.asarray(im))

    def close(self, count: int) -> list[Path]:
        if not self.frames:
            return []
        ctx = self.context
        arr = np.stack(self.frames)
        if arr.ndim == 3 and arr.dtype != np.uint8 and arr.dtype != np.uint16:
            arr = arr.astype(np.uint16)
        units = "HU" if self.series.modality == "CT" and ctx["rescale"] else None
        write_secondary_capture(
            arr,
            self.dst,
            self.series,
            anonymize=ctx["anonymize"],
            rescale=ctx["rescale"],
            units=units,
            fps=ctx["fps"],
            pixel_spacing_mm=ctx["spacing"],
            description=ctx["description"],
            burned_in=ctx["burned_in"],
        )
        return [self.dst]


def _make_sink(fmt: str, outdir: Path, label: str, fps: float, codec: str = "h264", depth: str = "8"):
    if fmt in IMAGE_FORMATS:
        return _ImageSink(outdir, label, fmt)
    if fmt in ("mp4", "mkv"):
        return _VideoSink(output_path(outdir, f"{label}{CODEC_EXT[codec]}"), fps, codec, depth in ("16", "full"))
    if fmt == "gif":
        return _GifSink(output_path(outdir, f"{label}.gif"), fps)
    raise ValueError(f"unknown format '{fmt}'")

"""Export profiles: named sets of export options (built-in or saved by the user).

User profiles are small JSON files in the tomolux configuration folder:
- Windows: ``%APPDATA%\\tomolux\\profiles``
- macOS: ``~/Library/Application Support/tomolux/profiles``
- Linux: ``$XDG_CONFIG_HOME/tomolux/profiles`` (default ``~/.config/tomolux/profiles``)
``TOMOLUX_CONFIG_DIR`` overrides the folder. Profiles never contain paths or patient data.
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from .i18n import N_
from .security import safe_name


@dataclass
class ExportOptions:
    formats: list[str] = field(default_factory=lambda: ["auto"])
    depth: str = "8"
    video_codec: str = "auto"
    window: str | None = None  # "dicom", "auto", a CT preset or "C,W"
    invert: bool | None = None
    scale: float | None = None  # None: enlarge small images automatically
    fps: float | None = None
    fix_aspect: bool = True
    planes: list[str] = field(default_factory=lambda: ["acquired"])
    annotate: bool = False
    sheet_tiles: int = 30
    colormap: str | None = None
    slab: str | None = None  # "mip:10", "minip:all", ...
    overlays: bool = False
    anonymize: bool = True
    masks: list[tuple[int, int, int, int]] = field(default_factory=list)
    deface: bool = False

    def to_dict(self) -> dict:
        d = asdict(self)
        d["masks"] = [list(m) for m in self.masks]
        return d

    @classmethod
    def from_dict(cls, data: dict) -> ExportOptions:
        known = {f.name for f in fields(cls)}
        values = {k: v for k, v in data.items() if k in known}
        if "masks" in values:
            values["masks"] = [tuple(int(v) for v in m) for m in values["masks"]]
        opts = cls(**values)
        opts.validate()
        return opts

    def validate(self) -> None:
        from .colormaps import COLORMAPS
        from .export import ALL_FORMATS, DEPTHS
        from .reformat import PLANES
        from .render import Slab
        from .video import VIDEO_CODECS

        if not self.formats or any(f not in ALL_FORMATS for f in self.formats):
            raise ValueError(f"unknown format in {self.formats}")
        if self.depth not in DEPTHS:
            raise ValueError(f"unknown depth {self.depth!r}")
        if self.video_codec not in ("auto", *VIDEO_CODECS):
            raise ValueError(f"unknown video codec {self.video_codec!r}")
        if any(p not in PLANES for p in self.planes):
            raise ValueError(f"unknown plane in {self.planes}")
        if self.colormap is not None and self.colormap not in COLORMAPS:
            raise ValueError(f"unknown colour map {self.colormap!r}")
        if self.slab is not None:
            Slab.parse(self.slab)
        if (self.scale is not None and self.scale <= 0) or self.sheet_tiles < 1:
            raise ValueError("scale and sheet tiles must be positive")


BUILTIN: dict[str, tuple[str, ExportOptions]] = {
    "teaching": (
        N_("PNG slices and MP4 videos with scale bar and orientation, anonymized"),
        ExportOptions(formats=["png", "auto"], annotate=True),  # auto: video only for clips and volumes
    ),
    "slides": (
        N_("Single PNG images, enlarged 2x, with scale bar and orientation"),
        ExportOptions(formats=["png"], scale=2.0, annotate=True),
    ),
    "contact-sheet": (
        N_("One overview page per series (PNG and PDF)"),
        ExportOptions(formats=["sheet", "pdf"], annotate=True, sheet_tiles=30),
    ),
    "archive": (
        N_("Lossless: original values as 16-bit PNG, MKV video and JSON"),
        ExportOptions(formats=["png", "mkv"], depth="full"),
    ),
    "analysis": (
        N_("Exact values as 32-bit float TIFF, no resampling"),
        ExportOptions(formats=["tiff"], depth="float", fix_aspect=False),
    ),
    "pacs": (
        N_("DICOM Secondary Capture, anonymized (16-bit lossless values)"),
        ExportOptions(formats=["dcm"], depth="full"),
    ),
}


def config_dir() -> Path:
    override = os.environ.get("TOMOLUX_CONFIG_DIR")
    if override:
        return Path(override)
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home())) / "tomolux"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "tomolux"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "tomolux"


def profiles_dir() -> Path:
    folder = config_dir() / "profiles"
    legacy = config_dir().with_name("medconv") / "profiles"  # before the rename (0.2.x)
    if not folder.exists() and legacy.is_dir() and not os.environ.get("TOMOLUX_CONFIG_DIR"):
        import shutil

        shutil.copytree(legacy, folder)
    return folder


def _path(name: str) -> Path:
    clean = safe_name(name, fallback="")
    if not clean or clean != name:
        raise ValueError(f"invalid profile name {name!r}: use letters, digits, '-', '_' or '.'")
    return profiles_dir() / f"{clean}.json"


def user_profiles() -> dict[str, ExportOptions]:
    out: dict[str, ExportOptions] = {}
    folder = profiles_dir()
    if folder.is_dir():
        for f in sorted(folder.glob("*.json")):
            try:
                out[f.stem] = ExportOptions.from_dict(json.loads(f.read_text(encoding="utf-8")))
            except (ValueError, TypeError, json.JSONDecodeError):
                continue  # a broken file is ignored, not fatal
    return out


def all_profiles() -> dict[str, tuple[str, ExportOptions, bool]]:
    """name -> (description, options, built-in?); user profiles override built-in ones."""
    out = {name: (desc, opts, True) for name, (desc, opts) in BUILTIN.items()}
    for name, opts in user_profiles().items():
        out[name] = ("", opts, False)
    return out


def load_profile(name: str) -> ExportOptions:
    profiles = all_profiles()
    if name not in profiles:
        raise KeyError(name)
    return ExportOptions.from_dict(profiles[name][1].to_dict())  # a copy


def save_profile(name: str, opts: ExportOptions) -> Path:
    opts.validate()
    path = _path(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(opts.to_dict(), indent=2), encoding="utf-8")
    return path


def delete_profile(name: str) -> bool:
    path = _path(name)
    if path.exists():
        path.unlink()
        return True
    return False

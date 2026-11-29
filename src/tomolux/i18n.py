"""Minimal translation support (gettext-style, no build step).

User-facing strings are written in English in the code and wrapped in ``tr()``. Each
language has a JSON catalogue in ``tomolux/locales/<code>.json`` mapping the English
text to its translation; missing entries fall back to English. ``{name}`` placeholders
are filled after translation, so word order can change between languages.

Messages raised by third-party libraries (pydicom, ffmpeg, ...) stay in English.
"""

from __future__ import annotations

import json
import os
from importlib import resources

LANGUAGES: dict[str, str] = {
    "en": "English",
    "it": "Italiano",
    "fr": "Français",
    "de": "Deutsch",
    "es": "Español",
}
DEFAULT_LANGUAGE = "en"

_current = DEFAULT_LANGUAGE
_catalog: dict[str, str] = {}


def load_catalog(code: str) -> dict[str, str]:
    if code == DEFAULT_LANGUAGE:
        return {}
    try:
        text = resources.files("tomolux").joinpath("locales").joinpath(f"{code}.json").read_text(encoding="utf-8")
    except (FileNotFoundError, OSError):
        return {}
    return {k: v for k, v in json.loads(text).items() if isinstance(v, str) and v}


def set_language(code: str | None) -> str:
    """Switch language; unknown codes fall back to English. Returns the active code."""
    global _current, _catalog
    code = (code or DEFAULT_LANGUAGE).split("_")[0].split("-")[0].lower()
    if code not in LANGUAGES:
        code = DEFAULT_LANGUAGE
    _current, _catalog = code, load_catalog(code)
    return code


def get_language() -> str:
    return _current


def env_language() -> str | None:
    """Language requested through TOMOLUX_LANG (the default stays English, not the OS locale)."""
    return os.environ.get("TOMOLUX_LANG") or None


def N_(text: str) -> str:  # noqa: N802 - gettext convention
    """Mark a string for translation without translating it (translated later with ``tr``)."""
    return text


def tr(text: str, **values: object) -> str:
    """Translate ``text`` and fill ``{placeholders}``."""
    out = _catalog.get(text, text)
    if values:
        try:
            return out.format(**values)
        except (KeyError, IndexError, ValueError):
            return text.format(**values)  # a broken translation never hides the message
    return out

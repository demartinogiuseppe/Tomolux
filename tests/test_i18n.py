"""Translations: catalogue completeness, CLI language selection, fallbacks."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

from medconv import i18n
from medconv.cli import main

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from i18n_extract import check, extract  # noqa: E402

PLACEHOLDER = re.compile(r"\{[^{}]*\}")


@pytest.fixture(autouse=True)
def english_afterwards():
    yield
    i18n.set_language("en")


def test_every_string_is_translated_in_every_language():
    report = check()
    assert set(report) == set(i18n.LANGUAGES) - {"en"}
    for code, r in report.items():
        assert r["missing"] == [], (code, r["missing"][:5])
        assert r["obsolete"] == [], (code, r["obsolete"][:5])
    assert len(extract()) > 150


def test_placeholders_are_preserved():
    for cat in (ROOT / "src" / "medconv" / "locales").glob("*.json"):
        for en, translated in json.loads(cat.read_text(encoding="utf-8")).items():
            assert sorted(PLACEHOLDER.findall(en)) == sorted(PLACEHOLDER.findall(translated)), (cat.stem, en)


def test_tr_switch_and_fallbacks():
    assert i18n.get_language() == "en"
    assert i18n.tr("Settings") == "Settings"
    assert i18n.set_language("it") == "it" and i18n.tr("Settings") == "Impostazioni"
    assert i18n.tr("{n} series loaded", n=3) == "3 serie caricate"
    assert i18n.tr("a string nobody translated") == "a string nobody translated"
    assert i18n.set_language("de_DE.UTF-8") == "de" and i18n.tr("Settings") == "Einstellungen"
    assert i18n.set_language("xx") == "en"
    i18n.set_language("it")
    i18n._catalog["{n} series loaded"] = "{wrong} serie"  # a broken translation never hides the message
    assert i18n.tr("{n} series loaded", n=2) == "2 series loaded"


def test_default_is_english_even_with_a_foreign_locale(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("LANG", "it_IT.UTF-8")
    monkeypatch.delenv("MEDCONV_LANG", raising=False)
    assert main(["info", str(tmp_path)]) == 1
    assert "no image series found" in capsys.readouterr().err


@pytest.mark.parametrize("code,expected", [("it", "nessuna serie di immagini trovata"),
                                           ("fr", "aucune série d'images trouvée"),
                                           ("de", "keine Bildserien gefunden"),
                                           ("es", "no se encontraron series de imágenes")])
def test_cli_lang_option(capsys, tmp_path, code, expected):
    assert main(["--lang", code, "info", str(tmp_path)]) == 1
    assert expected in capsys.readouterr().err


def test_cli_env_language_and_translated_help(monkeypatch, capsys):
    monkeypatch.setenv("MEDCONV_LANG", "it")
    with pytest.raises(SystemExit):
        main(["convert", "--help"])
    out = capsys.readouterr().out
    assert "cartella di destinazione" in out and "mantieni il testo impresso" in out


def test_cli_messages_in_italian(us_with_text, tmp_path, capsys):
    assert main(["--lang", "it", "convert", str(us_with_text), "-o", str(tmp_path), "-f", "png"]) == 0
    out = capsys.readouterr().out
    assert "fotogrammi" in out and "testo impresso oscurato" in out

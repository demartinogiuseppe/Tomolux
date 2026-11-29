"""Persistent user preferences for the player, and the settings dialog.

Only these three preferences are stored (Qt's per-user settings file). No paths,
recent files or other data that could contain patient names are ever written.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from PySide6.QtCore import QLibraryInfo, QSettings, QTranslator
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QWidget,
)

from ..i18n import DEFAULT_LANGUAGE, LANGUAGES, set_language, tr


@dataclass
class Settings:
    language: str = DEFAULT_LANGUAGE
    anonymize: bool = True  # exports hide burned-in text in ultrasound images
    show_burned_text: bool = False  # the viewer shows burned-in text
    accepted_terms: str = ""  # TERMS_VERSION the user accepted at first start


def _store() -> QSettings:
    path = os.environ.get("TOMOLUX_SETTINGS")  # tests and portable installs
    if path:
        return QSettings(path, QSettings.Format.IniFormat)
    store = QSettings("tomolux", "tomolux")
    if not store.allKeys():  # first start after the rename from medconv (0.2.x): keep the preferences
        old = QSettings("medconv", "medconv")
        for key in old.allKeys():
            store.setValue(key, old.value(key))
    return store


def _bool(value, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).lower() in ("1", "true", "yes")


def load_settings() -> Settings:
    st = _store()
    lang = str(st.value("language", DEFAULT_LANGUAGE))
    return Settings(
        language=lang if lang in LANGUAGES else DEFAULT_LANGUAGE,
        anonymize=_bool(st.value("anonymize"), True),
        show_burned_text=_bool(st.value("show_burned_text"), False),
        accepted_terms=str(st.value("accepted_terms", "") or ""),
    )


def save_settings(s: Settings) -> None:
    st = _store()
    st.setValue("language", s.language)
    st.setValue("anonymize", s.anonymize)
    st.setValue("show_burned_text", s.show_burned_text)
    st.setValue("accepted_terms", s.accepted_terms)
    st.sync()


_qt_translators: list[QTranslator] = []


def apply_language(code: str) -> str:
    """Switch tomolux's strings and Qt's own dialogs (buttons, file dialogs) to ``code``."""
    code = set_language(code)
    app = QApplication.instance()
    if app is not None:
        for t in _qt_translators:
            app.removeTranslator(t)
        _qt_translators.clear()
        if code != DEFAULT_LANGUAGE:
            folder = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
            t = QTranslator(app)
            if t.load(f"qtbase_{code}", folder):
                app.installTranslator(t)
                _qt_translators.append(t)
    return code


class SettingsDialog(QDialog):
    def __init__(self, parent: QWidget, current: Settings):
        super().__init__(parent)
        self.setWindowTitle(tr("Settings"))
        form = QFormLayout(self)

        self.language = QComboBox()
        for code, name in LANGUAGES.items():
            self.language.addItem(name, code)
        self._accepted_terms = current.accepted_terms
        self.language.setCurrentIndex(self.language.findData(current.language))
        form.addRow(tr("Language"), self.language)

        self.anonymize = QCheckBox(tr("Anonymize exports (recommended)"))
        self.anonymize.setChecked(current.anonymize)
        form.addRow(self.anonymize)
        a_note = QLabel(
            tr(
                "Exported images and videos never contain DICOM metadata. With this option, text burned "
                "into ultrasound images (name, date, hospital) is also blacked out, using the image regions "
                "recorded by the scanner. Files without usable regions are reported."
            )
        )
        a_note.setWordWrap(True)
        a_note.setStyleSheet("color: gray;")
        form.addRow(a_note)

        self.show_text = QCheckBox(tr("Show burned-in text in the viewer"))
        self.show_text.setChecked(current.show_burned_text)
        form.addRow(self.show_text)
        s_note = QLabel(tr("Only affects what you see on screen; exports follow the option above."))
        s_note.setWordWrap(True)
        s_note.setStyleSheet("color: gray;")
        form.addRow(s_note)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self.setMinimumWidth(480)

    def result_settings(self) -> Settings:
        return Settings(
            language=self.language.currentData(),
            anonymize=self.anonymize.isChecked(),
            show_burned_text=self.show_text.isChecked(),
            accepted_terms=self._accepted_terms,
        )

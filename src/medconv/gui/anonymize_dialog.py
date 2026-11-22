"""'Anonymize DICOM…' dialog: de-identified copies of the loaded DICOM files."""

from __future__ import annotations

import secrets
from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from ..anonymize import AnonymizeOptions
from ..i18n import tr


class AnonymizeDialog(QDialog):
    def __init__(self, parent: QWidget, start_dir: str, n_series: int):
        super().__init__(parent)
        self.setWindowTitle(tr("Anonymize DICOM"))
        form = QFormLayout(self)
        intro = QLabel(tr("Writes de-identified copies of the DICOM files. The originals are not changed."))
        intro.setWordWrap(True)
        form.addRow(intro)

        scope = QVBoxLayout()
        self.scope_current = QRadioButton(tr("Current series"))
        self.scope_all = QRadioButton(tr("All {n} loaded series", n=n_series))
        self.scope_current.setChecked(True)
        scope.addWidget(self.scope_current)
        scope.addWidget(self.scope_all)
        form.addRow(tr("What"), scope)

        out_row = QHBoxLayout()
        self.outdir = QLineEdit(start_dir)
        browse = QPushButton("…")
        browse.clicked.connect(self._browse)
        out_row.addWidget(self.outdir)
        out_row.addWidget(browse)
        form.addRow(tr("Output folder"), out_row)

        self.dates = QComboBox()
        for key, text in (("remove", tr("remove")), ("shift", tr("shift (keep intervals)")), ("keep", tr("keep"))):
            self.dates.addItem(text, key)
        form.addRow(tr("Dates"), self.dates)
        self.pseudonym = QCheckBox(tr("A code per patient (ANON-…) instead of ANONYMOUS"))
        self.pseudonym.setChecked(True)
        form.addRow(self.pseudonym)
        self.descriptions = QCheckBox(tr("Keep study/series descriptions (free text)"))
        form.addRow(self.descriptions)
        self.characteristics = QCheckBox(tr("Keep patient age, sex, size and weight"))
        form.addRow(self.characteristics)
        self.pixels = QCheckBox(tr("Remove burned-in text (ultrasound regions and manual masks)"))
        self.pixels.setChecked(True)
        form.addRow(self.pixels)
        self.deface = QCheckBox(tr("Remove the face from head CT/MR volumes (experimental)"))
        self.deface.setToolTip(tr("Geometric cut in front of and below the eyes. Always check the result."))
        form.addRow(self.deface)
        self.salt = QLineEdit()
        self.salt.setEchoMode(QLineEdit.EchoMode.Password)
        self.salt.setPlaceholderText(tr("empty = random (codes differ on every run)"))
        form.addRow(tr("Secret"), self.salt)
        note = QLabel(
            tr(
                "Use the same secret to give a patient the same code and dates in later batches. "
                "Keep it private: with the originals it allows re-identification."
            )
        )
        note.setWordWrap(True)
        note.setStyleSheet("color: gray;")
        form.addRow(note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self.setMinimumWidth(520)

    def _browse(self) -> None:
        d = QFileDialog.getExistingDirectory(self, tr("Output folder"), self.outdir.text())
        if d:
            self.outdir.setText(d)

    def options(self) -> AnonymizeOptions:
        return AnonymizeOptions(
            dates=self.dates.currentData(),
            keep_descriptions=self.descriptions.isChecked(),
            keep_characteristics=self.characteristics.isChecked(),
            pseudonym=self.pseudonym.isChecked(),
        )

    def secret(self) -> str:
        return self.salt.text() or secrets.token_hex(16)

    def output(self) -> Path:
        return Path(self.outdir.text()).expanduser()

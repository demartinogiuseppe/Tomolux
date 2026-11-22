"""DICOM tag browser dialog: every tag, searchable, patient data hidden by default."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QSpinBox,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..i18n import tr
from ..tags import TagRow, filter_rows, read_tags


class TagBrowser(QDialog):
    def __init__(self, parent: QWidget, files: list[Path], start_index: int = 0):
        super().__init__(parent)
        self.setWindowTitle(tr("DICOM tags"))
        self.resize(900, 650)
        self.files = files
        self._reveal = False
        self._rows: list[TagRow] = []

        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Search tag, name or value…"))
        self.search.textChanged.connect(self._fill)
        top.addWidget(self.search, 1)
        self.file_spin = QSpinBox()
        self.file_spin.setRange(1, max(1, len(files)))
        self.file_spin.setValue(min(len(files), start_index + 1))
        self.file_spin.setPrefix(tr("File") + " ")
        self.file_spin.setSuffix(f" / {len(files)}")
        self.file_spin.valueChanged.connect(self._load)
        self.file_spin.setVisible(len(files) > 1)
        top.addWidget(self.file_spin)
        self.reveal_cb = QCheckBox(tr("Show patient data"))
        self.reveal_cb.clicked.connect(self._on_reveal_clicked)
        top.addWidget(self.reveal_cb)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels([tr("Tag"), tr("Name"), "VR", tr("Value")])
        self.tree.setRootIsDecorated(True)
        self.tree.setUniformRowHeights(True)
        self.tree.header().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        mono = QFont("monospace")
        mono.setStyleHint(QFont.StyleHint.TypeWriter)
        self.tree.setFont(mono)

        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color: gray;")
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)

        lay = QVBoxLayout(self)
        lay.addLayout(top)
        lay.addWidget(self.tree, 1)
        lay.addWidget(self.note)
        lay.addWidget(buttons)
        self._load()

    # -------------------------------------------------------------- data

    def _load(self) -> None:
        path = self.files[self.file_spin.value() - 1]
        try:
            self._rows = read_tags(path, reveal=self._reveal)
        except Exception as exc:  # noqa: BLE001
            self._rows = []
            self.note.setText(tr("Cannot read the tags of this file: {error}", error=exc))
            self.tree.clear()
            return
        self._fill()

    def _fill(self) -> None:
        rows = filter_rows(self._rows, self.search.text())
        self.tree.clear()
        parents: dict[int, QTreeWidgetItem] = {}
        for r in rows:
            item = QTreeWidgetItem([r.tag, r.name, r.vr, r.value])
            item.setTextAlignment(0, Qt.AlignmentFlag.AlignLeft)
            if r.identifying and not self._reveal:
                item.setForeground(3, Qt.GlobalColor.gray)
                item.setToolTip(3, tr("Hidden: may identify a person"))
            parent = parents.get(r.depth - 1) if r.depth and not self.search.text() else None
            if parent is not None:
                parent.addChild(item)
            else:
                self.tree.addTopLevelItem(item)
            parents[r.depth] = item
        self.tree.expandAll()
        for col in range(3):
            self.tree.resizeColumnToContents(col)
        hidden = sum(1 for r in self._rows if r.identifying)
        if self._reveal:
            self.note.setText(tr("Patient data is visible. Do not share screenshots of this window."))
        else:
            self.note.setText(tr("{n} values that may identify a person are hidden.", n=hidden))

    # -------------------------------------------------------------- reveal

    def _on_reveal_clicked(self, checked: bool) -> None:
        if checked and not self.confirm_reveal():
            self.reveal_cb.setChecked(False)
            return
        self.set_reveal(checked)

    def confirm_reveal(self) -> bool:  # separate so tests can bypass the modal question
        answer = QMessageBox.question(
            self,
            tr("Show patient data"),
            tr("Names, dates, IDs and other identifying values will be shown on screen. Continue?"),
        )
        return answer == QMessageBox.StandardButton.Yes

    def set_reveal(self, on: bool) -> None:
        self._reveal = on
        self.reveal_cb.setChecked(on)
        self._load()

    def visible_values(self) -> list[str]:
        out = []
        stack = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        while stack:
            item = stack.pop()
            if item is None:
                continue
            out.append(item.text(3))
            stack.extend(item.child(i) for i in range(item.childCount()))
        return out

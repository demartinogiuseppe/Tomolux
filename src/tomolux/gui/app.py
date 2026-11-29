"""Tomolux desktop player: browse series, scroll/play frames, adjust window, export."""

from __future__ import annotations

import sys
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QThread, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QImage, QKeySequence, QPainter, QPen, QPixmap, QTransform
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDockWidget,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGraphicsLineItem,
    QGraphicsPixmapItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsView,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QRadioButton,
    QStyle,
    QTableWidget,
    QTableWidgetItem,
    QToolBar,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..anonymize import anonymize_files
from ..colormaps import COLORMAPS, default_colormap
from ..export import DEFAULT_FPS, ViewOptions, export_series, plan_export
from ..i18n import N_, tr
from ..loader import load
from ..masking import AVAILABLE, UNAVAILABLE, normalize_rect, visible
from ..model import Series
from ..profiles import ExportOptions, all_profiles, load_profile, save_profile
from ..reformat import available_planes, reformat
from ..render import CT_PRESETS, Slab, render_frame, resolve_window, to_pil
from ..security import safe_name
from ..volume_export import VOLUME_FORMAT_NAMES
from .anonymize_dialog import AnonymizeDialog
from .layouts import LAYOUTS, LayoutController
from .settings import Settings, SettingsDialog, apply_language, load_settings, save_settings
from .tagbrowser import TagBrowser
from .transport import PREVIEW_SIZE, TransportBar

WINDOW_CHOICES = ["dicom", "auto", "full", *CT_PRESETS]
# names shown in combos / info table; marked for translation
_LABELS = [
    N_("dicom"),
    N_("auto"),
    N_("full"),
    N_("brain"),
    N_("subdural"),
    N_("stroke"),
    N_("soft"),
    N_("mediastinum"),
    N_("liver"),
    N_("lung"),
    N_("bone"),
    N_("acquired"),
    N_("axial"),
    N_("coronal"),
    N_("sagittal"),
    N_("image"),
    N_("volume"),
    N_("cine"),
    N_("video"),
    N_("stills"),
    N_("gray"),
    N_("hot"),
    N_("hot iron"),
    N_("viridis"),
    N_("rainbow"),
    # technical metadata keys (info table)
    N_("Modality"),
    N_("Sop class"),
    N_("Transfer syntax"),
    N_("Photometric"),
    N_("Bits stored"),
    N_("Pixel spacing"),
    N_("Manufacturer"),
    N_("Series description"),
    N_("Format"),
    N_("Dims"),
    N_("Voxel mm"),
    N_("Note"),
    N_("Study description"),
    N_("Type of data"),
    N_("Number format"),
    N_("Duration s"),
    N_("Codec"),
]
_WINDOWS: list[QMainWindow] = []  # keeps windows alive across a language switch


def disclaimer() -> str:
    return tr("Not a medical device — not for diagnostic use")


def terms_box(parent: QWidget | None = None) -> tuple[QMessageBox, QPushButton]:
    """The terms-of-use dialog and its "I accept" button."""
    from ..terms import terms_paragraphs

    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Warning)
    box.setWindowTitle(tr("Terms of use"))
    box.setText("<b>" + disclaimer() + "</b>")
    box.setInformativeText("\n\n".join(terms_paragraphs()))
    accept = box.addButton(tr("I accept"), QMessageBox.ButtonRole.AcceptRole)
    box.addButton(tr("Quit"), QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(accept)
    return box, accept


def accept_terms(parent: QWidget | None = None) -> bool:
    """Terms of use at first start: True if the user accepts them."""
    box, accept = terms_box(parent)
    box.exec()
    return box.clickedButton() is accept


# --------------------------------------------------------------------------- helpers


def to_qimage(pixels: np.ndarray) -> QImage:
    """uint8 (H,W) or (H,W,3) array -> QImage (deep copy, safe to keep)."""
    pixels = np.ascontiguousarray(pixels)
    h, w = pixels.shape[:2]
    if pixels.ndim == 2:
        img = QImage(pixels.data, w, h, pixels.strides[0], QImage.Format.Format_Grayscale8)
    else:
        img = QImage(pixels.data, w, h, pixels.strides[0], QImage.Format.Format_RGB888)
    return img.copy()


def _message(parent: QWidget, icon: QMessageBox.Icon, text: str) -> None:
    """Message box that never interprets text as HTML (messages can quote file contents)."""
    box = QMessageBox(icon, "Tomolux", text, QMessageBox.StandardButton.Ok, parent)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    box.open()  # window-modal but non-blocking: background work and tests keep running


class Task(QThread):
    """Run ``fn`` off the UI thread; emit ``done(result)`` or ``failed(message)``.

    With ``with_progress``, ``fn`` receives a ``report(stage, done, total)`` callback that
    is relayed to the UI through the ``progress`` signal.
    """

    done = Signal(object)
    failed = Signal(str)
    progress = Signal(str, int, int)

    def __init__(self, fn: Callable[..., object], parent: QObject | None = None, with_progress: bool = False):
        super().__init__(parent)
        self.fn = fn
        self.with_progress = with_progress

    def run(self) -> None:  # noqa: D401 - Qt override
        try:
            if self.with_progress:
                self.done.emit(self.fn(lambda stage, done, total: self.progress.emit(stage, done, total)))
            else:
                self.done.emit(self.fn())
        except Exception as exc:  # noqa: BLE001 - surfaced to the user
            traceback.print_exc()
            self.failed.emit(f"{type(exc).__name__}: {exc}")


@dataclass
class ViewState:
    """Per-series display state, kept when switching between series."""

    plane: str = "acquired"
    frame: int = 0
    window: tuple[float, float] | None = None
    invert: bool | None = None
    preset: str = "dicom"
    colormap: str = "gray"
    projection: str = "none"
    slab_mm: float = 10.0
    overlays: bool = False

    def view_options(self) -> ViewOptions:
        slab = Slab(self.projection, self.slab_mm if self.slab_mm > 0 else None) if self.projection != "none" else None
        return ViewOptions(self.colormap, slab, self.overlays)


# --------------------------------------------------------------------------- image view


class ImageView(QGraphicsView):
    """Zoom (Ctrl+wheel), pan (left drag), window/level (right drag), scroll frames (wheel)."""

    frame_step = Signal(int)
    window_drag = Signal(float, float)  # dx, dy in screen pixels
    hover = Signal(int, int)  # pixel row, col (or -1)
    rect_drawn = Signal(int, int, int, int)  # x0, y0, x1, y1 in image pixels (mask tool)
    clicked = Signal(int, int)  # row, col of a left click without dragging

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.item = QGraphicsPixmapItem()
        self.item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self.scene().addItem(self.item)
        self.setBackgroundBrush(Qt.GlobalColor.black)
        self.setRenderHints(QPainter.RenderHint.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setMouseTracking(True)
        self._wl_origin: QPointF | None = None
        self._auto_fit = True
        self._aspect = 1.0
        self._mask_mode = False
        self._mask_start: QPointF | None = None
        self._rubber: QGraphicsRectItem | None = None
        self._outlines: list[QGraphicsRectItem] = []
        self._press_pos: QPointF | None = None
        self._cross: list[QGraphicsLineItem] = []

    def set_crosshair(self, point: tuple[float, float] | None) -> None:
        """Crosshair lines through image pixel (x, y); None hides them."""
        for item in self._cross:
            self.scene().removeItem(item)
        self._cross = []
        pm = self.item.pixmap()
        if point is None or pm.isNull():
            return
        x, y = point[0] + 0.5, point[1] + 0.5
        pen = QPen(QColor(0, 200, 255))
        pen.setCosmetic(True)
        h, w = float(pm.height()), float(pm.width())
        for x0, y0, x1, y1 in ((x, 0.0, x, h), (0.0, y, w, y)):
            item = QGraphicsLineItem(x0, y0, x1, y1, self.item)
            item.setPen(pen)
            self._cross.append(item)

    # ---------------------------------------------------------------- mask tool

    def set_mask_mode(self, on: bool) -> None:
        """Left drag draws a rectangle (emitted as rect_drawn) instead of panning."""
        self._mask_mode = on
        self.setDragMode(QGraphicsView.DragMode.NoDrag if on else QGraphicsView.DragMode.ScrollHandDrag)
        self.viewport().setCursor(Qt.CursorShape.CrossCursor if on else Qt.CursorShape.OpenHandCursor)

    def _image_point(self, pos) -> QPointF:
        return self.item.mapFromScene(self.mapToScene(pos.toPoint()))

    def set_outlines(self, rects: list[tuple[int, int, int, int]]) -> None:
        """Show manual mask rectangles as dashed outlines over the image."""
        for item in self._outlines:
            self.scene().removeItem(item)
        self._outlines = []
        pen = QPen(QColor(255, 196, 0))
        pen.setStyle(Qt.PenStyle.DashLine)
        pen.setCosmetic(True)
        for x0, y0, x1, y1 in rects:
            item = QGraphicsRectItem(x0, y0, x1 - x0 + 1, y1 - y0 + 1, self.item)
            item.setPen(pen)
            self._outlines.append(item)

    def set_image(self, img: QImage, aspect: float) -> None:
        first = self.item.pixmap().isNull()
        changed = first or self.item.pixmap().size() != img.size() or aspect != self._aspect
        self.item.setPixmap(QPixmap.fromImage(img))
        self._aspect = aspect
        self.item.setTransform(QTransform.fromScale(1.0, aspect))
        self.scene().setSceneRect(QRectF(0, 0, img.width(), img.height() * aspect))
        if changed and self._auto_fit:
            self.fit()

    def clear(self) -> None:
        self.item.setPixmap(QPixmap())

    def fit(self) -> None:
        self._auto_fit = True
        if not self.item.pixmap().isNull():
            self.fitInView(self.scene().sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self._auto_fit:
            self.fit()

    def wheelEvent(self, event) -> None:  # noqa: N802
        delta = event.angleDelta().y()
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self._auto_fit = False
            factor = 1.25 if delta > 0 else 0.8
            self.scale(factor, factor)
        elif delta:
            self.frame_step.emit(-1 if delta > 0 else 1)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.RightButton:
            self._wl_origin = event.position()
            return
        if self._mask_mode and event.button() == Qt.MouseButton.LeftButton and not self.item.pixmap().isNull():
            self._mask_start = self._image_point(event.position())
            pen = QPen(QColor(255, 64, 64))
            pen.setCosmetic(True)
            self._rubber = QGraphicsRectItem(QRectF(self._mask_start, self._mask_start), self.item)
            self._rubber.setPen(pen)
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._auto_fit = False
            self._press_pos = event.position()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._mask_start is not None and self._rubber is not None:
            self._rubber.setRect(QRectF(self._mask_start, self._image_point(event.position())).normalized())
            return
        if self._wl_origin is not None:
            d = event.position() - self._wl_origin
            self._wl_origin = event.position()
            self.window_drag.emit(d.x(), d.y())
            return
        super().mouseMoveEvent(event)
        if not self.item.pixmap().isNull():
            p = self.item.mapFromScene(self.mapToScene(event.position().toPoint()))
            r, c = int(p.y()), int(p.x())
            pm = self.item.pixmap()
            self.hover.emit(r, c) if 0 <= r < pm.height() and 0 <= c < pm.width() else self.hover.emit(-1, -1)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.RightButton:
            self._wl_origin = None
            return
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self._press_pos is not None
            and self._mask_start is None
            and (event.position() - self._press_pos).manhattanLength() < 4
            and not self.item.pixmap().isNull()
        ):
            p = self._image_point(event.position())
            pm = self.item.pixmap()
            if 0 <= p.x() < pm.width() and 0 <= p.y() < pm.height():
                self.clicked.emit(int(p.y()), int(p.x()))
        self._press_pos = None
        if self._mask_start is not None and event.button() == Qt.MouseButton.LeftButton:
            end = self._image_point(event.position())
            start, self._mask_start = self._mask_start, None
            if self._rubber is not None:
                self.scene().removeItem(self._rubber)
                self._rubber = None
            pm = self.item.pixmap()
            x0, x1 = sorted((int(start.x()), int(end.x())))
            y0, y1 = sorted((int(start.y()), int(end.y())))
            x0, y0 = max(0, x0), max(0, y0)
            x1, y1 = min(pm.width() - 1, x1), min(pm.height() - 1, y1)
            if x1 > x0 and y1 > y0:  # ignore clicks without a drag
                self.rect_drawn.emit(x0, y0, x1, y1)
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        self.fit()

    def contextMenuEvent(self, event) -> None:  # noqa: N802 - right button is window/level
        event.accept()


# --------------------------------------------------------------------------- export dialog


class ExportDialog(QDialog):
    def __init__(self, parent: QWidget, n_series: int, start_dir: str, anonymize: bool = True):
        super().__init__(parent)
        self.setWindowTitle(tr("Export"))
        self.profile_view: ViewOptions | None = None  # colour map / projection from a chosen profile
        form = QFormLayout(self)

        prof_row = QHBoxLayout()
        self.profile = QComboBox()
        self.profile.addItem(tr("(custom)"), None)
        for name, (desc, _opts, _builtin) in sorted(all_profiles().items()):
            self.profile.addItem(name, name)
            self.profile.setItemData(self.profile.count() - 1, tr(desc) if desc else "", Qt.ItemDataRole.ToolTipRole)
        self.profile.currentIndexChanged.connect(self._profile_selected)
        save = QPushButton(tr("Save as profile…"))
        save.clicked.connect(self._save_profile)
        prof_row.addWidget(self.profile, 1)
        prof_row.addWidget(save)

        self.scope_current = QRadioButton(tr("Current series (current plane, window and inversion)"))
        self.scope_all = QRadioButton(tr("All {n} loaded series (each with its stored window)", n=n_series))
        self.scope_current.setChecked(True)
        form.addRow(tr("Profile"), prof_row)
        box = QGroupBox(tr("What"))
        v = QVBoxLayout(box)
        v.addWidget(self.scope_current)
        v.addWidget(self.scope_all)
        form.addRow(box)

        fmt_row = QHBoxLayout()
        self.formats: dict[str, QCheckBox] = {}
        names = {"sheet": tr("Contact sheet"), "pdf": "PDF", "dcm": "DICOM"}
        for f in ("png", "jpg", "tiff", "mp4", "mkv", "gif", "sheet", "pdf", "dcm"):
            cb = QCheckBox(names.get(f, f.upper()))
            if f in names:
                cb.setToolTip(tr("Many frames of the series on one page (PNG) or on A4-like pages (PDF)"))
            cb.setChecked(f in ("png", "mp4"))
            self.formats[f] = cb
            fmt_row.addWidget(cb)
        self.auto = QCheckBox(tr("Auto"))
        self.auto.setToolTip(tr("PNG for single images, MP4 for cine/video, both for volumes"))
        self.auto.toggled.connect(self._auto_toggled)
        fmt_row.addWidget(self.auto)
        form.addRow(tr("Formats"), fmt_row)
        vol_row = QHBoxLayout()
        self.volume_formats: dict[str, QCheckBox] = {}
        for f, text in VOLUME_FORMAT_NAMES.items():
            cb = QCheckBox(text)
            cb.setToolTip(
                tr(
                    "Original values of the whole volume with its geometry, for research software "
                    "(3D Slicer, ITK-SNAP, FSL, SPM, ...). Not for diagnostic use."
                )
            )
            self.volume_formats[f] = cb
            vol_row.addWidget(cb)
        vol_row.addStretch(1)
        form.addRow(tr("Volume files"), vol_row)

        out_row = QHBoxLayout()
        self.outdir = QLineEdit(start_dir)
        browse = QPushButton("…")
        browse.clicked.connect(self._browse)
        out_row.addWidget(self.outdir)
        out_row.addWidget(browse)
        form.addRow(tr("Output folder"), out_row)

        self.scale = QDoubleSpinBox()
        self.scale.setRange(0.0, 16)
        self.scale.setSpecialValueText(tr("auto"))  # 0: enlarge small images (PET, NM) automatically
        self.scale.setValue(0.0)
        self.scale.setSingleStep(0.5)
        form.addRow(tr("Scale"), self.scale)
        self.fps = QDoubleSpinBox()
        self.fps.setRange(0, 240)
        self.fps.setSpecialValueText(tr("from file"))
        form.addRow(tr("Video FPS"), self.fps)
        self.aspect = QCheckBox(tr("Correct non-square pixels"))
        self.aspect.setChecked(True)
        form.addRow(self.aspect)

        self.depth_box = QComboBox()
        for key, text in (
            ("8", tr("8-bit — windowed, for viewing and sharing")),
            ("16", tr("16-bit — windowed, smooth gradients (PNG/TIFF, 10-bit MP4)")),
            ("full", tr("16-bit full range — original values, lossless (PNG/TIFF/MKV)")),
            ("float", tr("32-bit float TIFF — exact original values")),
        ):
            self.depth_box.addItem(text, key)
        self.depth_box.setToolTip(
            tr(
                "CT/MR store 12–16 bits per pixel; 8-bit output keeps only the window you see.\n"
                "Above 8 bits a .json file next to the images explains how to get the "
                "original values (e.g. HU) back."
            )
        )
        form.addRow(tr("Bit depth"), self.depth_box)
        self.codec = QComboBox()
        for key, text in (
            ("auto", tr("Automatic")),
            ("h264", tr("H.264 8-bit MP4 — plays everywhere")),
            ("h265", tr("H.265 10-bit MP4 — 1024 grey levels")),
            ("ffv1", tr("FFV1 lossless MKV — 16-bit, exact")),
        ):
            self.codec.addItem(text, key)
        form.addRow(tr("Video codec"), self.codec)
        self.depth_box.currentIndexChanged.connect(self._depth_changed)
        self.anonymize = QCheckBox(tr("Anonymize: hide burned-in text in ultrasound images"))
        self.anonymize.setChecked(anonymize)
        form.addRow(self.anonymize)
        self.annotate = QCheckBox(tr("Add scale bar and orientation letters (8-bit output)"))
        form.addRow(self.annotate)
        note = QLabel(
            tr(
                "Exported files carry no DICOM metadata. Burned-in text can only be removed from "
                "ultrasound images that record their image regions; check other images by eye."
            )
        )
        note.setWordWrap(True)
        form.addRow(note)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _browse(self) -> None:
        d = QFileDialog.getExistingDirectory(self, tr("Output folder"), self.outdir.text())
        if d:
            self.outdir.setText(d)

    def _auto_toggled(self, on: bool) -> None:
        for cb in self.formats.values():
            cb.setEnabled(not on)

    def _depth_changed(self) -> None:
        """Pre-select formats that can hold the chosen depth."""
        depth = self.depth_box.currentData()
        if depth == "8" or self.auto.isChecked():
            return
        allowed = {
            "16": {"png", "tiff", "mp4", "mkv", "dcm"},
            "full": {"png", "tiff", "mkv", "dcm"},
            "float": {"tiff"},
        }[depth]
        for f, cb in self.formats.items():
            if cb.isChecked() and f not in allowed:
                cb.setChecked(False)
        if not any(cb.isChecked() for cb in self.formats.values()):
            self.formats["tiff" if depth == "float" else "png"].setChecked(True)

    def current_options(self) -> ExportOptions:
        """The dialog's settings as export options (for saving a profile)."""
        return ExportOptions(
            formats=self.chosen_formats() or ["auto"],
            depth=self.depth_box.currentData(),
            video_codec=self.codec.currentData(),
            scale=self.scale.value() or None,
            fps=self.fps.value() or None,
            fix_aspect=self.aspect.isChecked(),
            annotate=self.annotate.isChecked(),
            anonymize=self.anonymize.isChecked(),
        )

    def apply_profile(self, opts: ExportOptions) -> None:
        auto = "auto" in opts.formats
        self.auto.setChecked(auto)
        for f, cb in self.formats.items():
            cb.setChecked(f in opts.formats)
        for f, cb in self.volume_formats.items():
            cb.setChecked(f in opts.formats)
        self.depth_box.setCurrentIndex(max(0, self.depth_box.findData(opts.depth)))
        self.codec.setCurrentIndex(max(0, self.codec.findData(opts.video_codec)))
        self.scale.setValue(opts.scale or 0.0)
        self.fps.setValue(opts.fps or 0)
        self.aspect.setChecked(opts.fix_aspect)
        self.annotate.setChecked(opts.annotate)
        self.anonymize.setChecked(opts.anonymize)
        self.profile_view = ViewOptions(opts.colormap, Slab.parse(opts.slab) if opts.slab else None, opts.overlays)

    def _profile_selected(self) -> None:
        name = self.profile.currentData()
        self.profile_view = None
        if name:
            self.apply_profile(load_profile(name))

    def _save_profile(self) -> None:
        name, ok = QInputDialog.getText(self, tr("Save as profile…"), tr("Profile name (letters, digits, - and _):"))
        if not ok or not name.strip():
            return
        try:
            save_profile(name.strip(), self.current_options())
        except ValueError as exc:
            _message(self, QMessageBox.Icon.Warning, str(exc))
            return
        if self.profile.findData(name.strip()) < 0:
            self.profile.addItem(name.strip(), name.strip())
        self.profile.blockSignals(True)
        self.profile.setCurrentIndex(self.profile.findData(name.strip()))
        self.profile.blockSignals(False)

    def chosen_formats(self) -> list[str]:
        volume = [f for f, cb in self.volume_formats.items() if cb.isChecked()]
        if self.auto.isChecked():
            return ["auto", *volume]
        return [f for f, cb in self.formats.items() if cb.isChecked()] + volume


# --------------------------------------------------------------------------- main window


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings | None = None) -> None:
        super().__init__()
        self.settings = settings or load_settings()
        self.setWindowTitle(f"Tomolux {__version__} — {disclaimer()}")
        self.resize(1280, 820)
        self.setAcceptDrops(True)

        self.series: list[Series] = []
        self.states: dict[int, ViewState] = {}
        self.reformats: dict[tuple[int, str], Series] = {}
        self.current: Series | None = None
        self.current_idx = -1
        self._tasks: list[Task] = []
        self._last_dir = str(Path.home())

        self.view = ImageView()
        self.view.frame_step.connect(lambda d: self.transport.step(d) if self.current else None)
        self.view.window_drag.connect(self._on_window_drag)
        self.view.hover.connect(self._on_hover)
        self.view.rect_drawn.connect(self.add_mask)

        # bottom: transport controls (slider, play/pause/stop/reverse, step, loop, speed)
        self.transport = TransportBar()
        self.transport.frame_requested.connect(self.set_frame)
        self.transport.set_preview_provider(self._preview)

        central = QWidget()
        lay = QVBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        self.layouts = LayoutController(self, ImageView)
        lay.addWidget(self.layouts.build(self.view), 1)
        lay.addWidget(self.transport)
        self.setCentralWidget(central)

        self._build_series_dock()
        self._build_controls_dock()
        self._build_toolbar()

        self.value_label = QLabel()
        self.statusBar().addWidget(self.value_label, 1)
        warn = QLabel(f"⚠ {disclaimer()}")
        warn.setStyleSheet("color: #c0392b; font-weight: bold;")
        self.statusBar().addPermanentWidget(warn)
        self._set_enabled(False)

    # ----------------------------------------------------------------- layout

    def _build_toolbar(self) -> None:
        tb = QToolBar(tr("Main"))
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.addToolBar(tb)
        st = self.style()

        def act(text, icon, slot, shortcut=None):
            a = QAction(st.standardIcon(icon), text, self)
            a.triggered.connect(slot)
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
            tb.addAction(a)
            return a

        act(tr("Open files"), QStyle.StandardPixmap.SP_DialogOpenButton, self.open_files, "Ctrl+O")
        act(tr("Open folder"), QStyle.StandardPixmap.SP_DirOpenIcon, self.open_folder, "Ctrl+Shift+O")
        tb.addSeparator()
        self.export_act = act(tr("Export…"), QStyle.StandardPixmap.SP_DialogSaveButton, self.export_dialog, "Ctrl+E")
        self.anon_act = act(tr("Anonymize…"), QStyle.StandardPixmap.SP_DialogResetButton, self.anonymize_dialog)
        self.snap_act = act(tr("Save frame"), QStyle.StandardPixmap.SP_FileIcon, self.save_frame, "Ctrl+S")
        tb.addSeparator()
        act(tr("Fit"), QStyle.StandardPixmap.SP_TitleBarMaxButton, self.view.fit, "F")
        tb.addSeparator()
        # manual masks: draw rectangles over burned-in text
        self.layout_combo = QComboBox()
        for mode in LAYOUTS:
            self.layout_combo.addItem(tr(mode), mode)
        self.layout_combo.setToolTip(tr("Layout: single view, side-by-side comparison, or 3 planes (Ctrl+1/2/3)"))
        self.layout_combo.currentIndexChanged.connect(lambda _i: self.set_layout(self.layout_combo.currentData()))
        tb.addWidget(self.layout_combo)
        for n, mode in enumerate(LAYOUTS, 1):
            a = QAction(self)
            a.setShortcut(QKeySequence(f"Ctrl+{n}"))
            a.triggered.connect(lambda _=False, m=mode: self.set_layout(m) if self.current else None)
            self.addAction(a)
        tb.addSeparator()
        self.tags_act = act(tr("DICOM tags"), QStyle.StandardPixmap.SP_FileDialogContentsView, self.show_tags, "Ctrl+T")
        self.mask_act = QAction(st.standardIcon(QStyle.StandardPixmap.SP_DialogNoButton), tr("Mask area"), self)
        self.mask_act.setCheckable(True)
        self.mask_act.setShortcut(QKeySequence("M"))
        self.mask_act.setToolTip(tr("Drag a rectangle over text to hide it in the viewer and in exports (M)"))
        self.mask_act.toggled.connect(self.view.set_mask_mode)
        tb.addAction(self.mask_act)
        menu = QMenu(self)
        self.undo_mask_act = menu.addAction(tr("Undo last mask"), self.undo_mask)
        self.undo_mask_act.setShortcut(QKeySequence.StandardKey.Undo)
        self.addAction(self.undo_mask_act)
        menu.addAction(tr("Clear masks of this series"), self.clear_masks)
        menu.addAction(tr("Apply these masks to all series of the same size"), self.copy_masks_to_same_size)
        button = tb.widgetForAction(self.mask_act)
        if isinstance(button, QToolButton):
            button.setMenu(menu)
            button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        tb.addSeparator()
        self.settings_act = act(
            tr("Settings"), QStyle.StandardPixmap.SP_FileDialogDetailedView, self.open_settings, "Ctrl+,"
        )
        act(tr("About"), QStyle.StandardPixmap.SP_MessageBoxInformation, self.about)

        t = self.transport
        shift = Qt.KeyboardModifier.ShiftModifier
        for key, slot in (
            (Qt.Key.Key_Space, t.toggle_play),
            (Qt.Key.Key_L, lambda: t.play(1)),
            (Qt.Key.Key_K, t.pause),
            (Qt.Key.Key_J, lambda: t.play(-1)),
            (Qt.Key.Key_Right, lambda: t.step(1)),
            (Qt.Key.Key_Down, lambda: t.step(1)),
            (Qt.Key.Key_Left, lambda: t.step(-1)),
            (Qt.Key.Key_Up, lambda: t.step(-1)),
            (QKeySequence(shift | Qt.Key.Key_Right), lambda: t.step(10)),
            (QKeySequence(shift | Qt.Key.Key_Left), lambda: t.step(-10)),
            (Qt.Key.Key_PageDown, lambda: t.step(10)),
            (Qt.Key.Key_PageUp, lambda: t.step(-10)),
            (Qt.Key.Key_Home, t.first),
            (Qt.Key.Key_End, t.last),
            (Qt.Key.Key_I, lambda: self.invert_cb.toggle()),
            (Qt.Key.Key_R, lambda: self._apply_preset("dicom")),
        ):
            a = QAction(self)
            a.setShortcut(QKeySequence(key))
            a.triggered.connect(lambda _=False, f=slot: f() if self.current else None)
            self.addAction(a)

    def _build_series_dock(self) -> None:
        self.series_tree = QTreeWidget()
        self.series_tree.setHeaderHidden(True)
        self.series_tree.setIconSize(QPixmap(64, 64).size())
        self.series_tree.setIndentation(14)
        self.series_tree.currentItemChanged.connect(self._on_tree_item)
        self._series_items: list[QTreeWidgetItem] = []
        dock = QDockWidget(tr("Series"), self)
        dock.setWidget(self.series_tree)
        dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetMovable)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, dock)

    def _build_controls_dock(self) -> None:
        w = QWidget()
        form = QFormLayout(w)
        self.plane_combo = QComboBox()
        self.plane_combo.currentIndexChanged.connect(lambda _: self._on_plane(self.plane_combo.currentData()))
        form.addRow(tr("Plane"), self.plane_combo)
        self.preset_combo = QComboBox()
        for name in WINDOW_CHOICES:
            self.preset_combo.addItem(tr(name), name)
        self.preset_combo.activated.connect(lambda i: self._apply_preset(self.preset_combo.itemData(i)))
        form.addRow(tr("Window"), self.preset_combo)
        self.center_spin = QDoubleSpinBox()
        self.width_spin = QDoubleSpinBox()
        for sp in (self.center_spin, self.width_spin):
            sp.setRange(-1e6, 1e6)
            sp.setDecimals(1)
            sp.setKeyboardTracking(False)
            sp.valueChanged.connect(self._on_window_spin)
        self.width_spin.setMinimum(1)
        form.addRow(tr("Center"), self.center_spin)
        form.addRow(tr("Width"), self.width_spin)
        self.invert_cb = QCheckBox(tr("Invert"))
        self.invert_cb.toggled.connect(self._on_invert)
        form.addRow(self.invert_cb)
        self.colormap_combo = QComboBox()
        for name in COLORMAPS:
            self.colormap_combo.addItem(tr(name), name)
        self.colormap_combo.currentIndexChanged.connect(self._on_view_option)
        form.addRow(tr("Colour map"), self.colormap_combo)
        proj_row = QHBoxLayout()
        self.projection_combo = QComboBox()
        for name, text in (("none", tr("none")), ("mip", "MIP"), ("minip", "MinIP"), ("mean", tr("average"))):
            self.projection_combo.addItem(text, name)
        self.projection_combo.setToolTip(tr("Thick-slab projection of volumes (e.g. MIP for CT angiography)"))
        self.projection_combo.currentIndexChanged.connect(self._on_view_option)
        self.slab_spin = QDoubleSpinBox()
        self.slab_spin.setRange(0, 500)
        self.slab_spin.setValue(10)
        self.slab_spin.setSuffix(" mm")
        self.slab_spin.setSpecialValueText(tr("whole volume"))
        self.slab_spin.setKeyboardTracking(False)
        self.slab_spin.valueChanged.connect(self._on_view_option)
        proj_row.addWidget(self.projection_combo, 1)
        proj_row.addWidget(self.slab_spin)
        form.addRow(tr("Projection"), proj_row)
        self.overlays_cb = QCheckBox(tr("DICOM overlays"))
        self.overlays_cb.setToolTip(tr("Graphics stored in the file; they may contain text"))
        self.overlays_cb.toggled.connect(self._on_view_option)
        form.addRow(self.overlays_cb)
        hint = QLabel(
            tr(
                "Wheel / ← →: frames · Shift+← → or PgUp/PgDn: ±10\n"
                "Space: play/pause · J / K / L: back / pause / forward\n"
                "Home / End: first / last · Ctrl+wheel: zoom\n"
                "Left drag: pan · Right drag: window · F: fit"
            )
        )
        hint.setStyleSheet("color: gray;")
        form.addRow(hint)

        self.info_table = QTableWidget(0, 2)
        self.info_table.setHorizontalHeaderLabels([tr("Property"), tr("Value")])
        self.info_table.verticalHeader().setVisible(False)
        self.info_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.info_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)

        box = QWidget()
        v = QVBoxLayout(box)
        v.addWidget(w)
        v.addWidget(QLabel(tr("Technical metadata (no patient data shown)")))
        v.addWidget(self.info_table, 1)
        dock = QDockWidget(tr("Display"), self)
        dock.setWidget(box)
        dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetMovable)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)

    def _set_enabled(self, on: bool) -> None:
        for wdg in (
            self.transport,
            self.plane_combo,
            self.preset_combo,
            self.center_spin,
            self.width_spin,
            self.invert_cb,
            self.export_act,
            self.mask_act,
            self.tags_act,
            self.anon_act,
            self.layout_combo,
            self.snap_act,
        ):
            wdg.setEnabled(on)

    # ----------------------------------------------------------------- loading

    def run_task(self, fn, on_done, label: str, with_progress: bool = False) -> Task:
        progress = QProgressDialog(label, "", 0, 0, self)
        progress.setCancelButton(None)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(300)
        task = Task(fn, self, with_progress)
        self._tasks.append(task)

        def on_progress(stage: str, done: int, total: int) -> None:
            progress.setLabelText(tr(stage) + (f"  {done} / {total}" if total else "…"))
            progress.setMaximum(max(0, total))
            progress.setValue(min(done, total) if total else 0)

        task.progress.connect(on_progress)

        def finish():
            progress.close()

        def forget():
            # drop the reference only once the thread has really ended: destroying a
            # QThread that is still running aborts the whole process
            if task in self._tasks:
                self._tasks.remove(task)

        def succeeded(result) -> None:
            finish()
            on_done(result)

        def failed(message: str) -> None:
            finish()
            _message(self, QMessageBox.Icon.Warning, message)

        task.done.connect(succeeded)
        task.failed.connect(failed)
        task.finished.connect(forget)
        task.start()
        return task

    def wait_for_tasks(self, timeout_ms: int = 30000) -> None:
        """Block until background work has finished (used on close and by tests)."""
        for t in list(self._tasks):
            t.wait(timeout_ms)
        QApplication.processEvents()

    def open_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, tr("Open files"), self._last_dir)
        if files:
            self.open_paths([Path(f) for f in files])

    def open_folder(self) -> None:
        d = QFileDialog.getExistingDirectory(self, tr("Open folder"), self._last_dir)
        if d:
            self.open_paths([Path(d)])

    def open_paths(self, paths: list[Path], wait: bool = False) -> None:
        self._last_dir = str(paths[0] if paths[0].is_dir() else paths[0].parent)

        def work(report):
            series, other = load(paths, progress=report)
            thumbs = []
            for n, s in enumerate(series, 1):  # thumbnails decode pixels: do it off the UI thread
                report(N_("Preparing previews"), n, len(series))
                thumbs.append(self._thumbnail_array(s))
            return series, other, thumbs

        task = self.run_task(work, self._on_loaded, tr("Reading files…"), with_progress=True)
        if wait:  # used by tests / command line
            task.wait()
            QApplication.processEvents()

    def _on_loaded(self, result) -> None:
        series, other, thumbs = result
        if not series:
            _message(self, QMessageBox.Icon.Information, tr("No supported images found."))
            return
        self.transport.pause()
        self.series, self.states, self.reformats = series, {}, {}
        self.layouts.refresh_series_list()
        self._populate_list(thumbs)
        self.select_index(0)
        msg = tr("{n} series loaded", n=len(series))
        if other:
            msg += tr(", {n} unsupported file(s) ignored", n=len(other))
        unmaskable = sum(s.mask_status == UNAVAILABLE for s in series)
        if unmaskable:
            msg += " · " + tr("{n} series may contain burned-in text that cannot be hidden automatically", n=unmaskable)
        self.statusBar().showMessage(msg, 10000)

    def _populate_list(self, thumbs: list[np.ndarray | None] | None = None) -> None:
        """Series grouped by study: Study → Series (non-DICOM files under 'Other files')."""
        tree = self.series_tree
        tree.blockSignals(True)
        tree.clear()
        self._series_items = []
        studies: dict[str, QTreeWidgetItem] = {}
        order: list[str] = []
        for s in self.series:
            key = str(s.info.get("study") or "")
            if key not in studies:
                order.append(key)
                studies[key] = QTreeWidgetItem()
                studies[key].setFlags(Qt.ItemFlag.ItemIsEnabled)
        for n, key in enumerate(order, 1):
            members = [s for s in self.series if str(s.info.get("study") or "") == key]
            modalities = ", ".join(dict.fromkeys(m.modality for m in members if m.modality))
            desc = next((str(m.info.get("study_description")) for m in members if m.info.get("study_description")), "")
            if key:
                title = tr("Study {n}", n=n)
                title += (f" · {modalities}" if modalities else "") + (f" · {desc[:40]}" if desc else "")
            else:
                title = tr("Other files")
            title += "  " + tr("({n} series)", n=len(members))
            item = studies[key]
            item.setText(0, title)
            font = item.font(0)
            font.setBold(True)
            item.setFont(0, font)
            tree.addTopLevelItem(item)
        for i, s in enumerate(self.series):
            sdesc = str(s.info.get("series_description") or "")[:40]
            text = tr(
                "{label}\n{kind} · {n} fr · {modality}",
                label=s.label,
                kind=tr(s.kind),
                n=s.num_frames or "?",
                modality=s.modality or s.info.get("format", ""),
            )
            child = QTreeWidgetItem([text + (f"\n{sdesc}" if sdesc else "")])
            child.setData(0, Qt.ItemDataRole.UserRole, i)
            arr = thumbs[i] if thumbs is not None and i < len(thumbs) else self._thumbnail_array(s)
            child.setIcon(0, self._icon(arr))
            studies[str(s.info.get("study") or "")].addChild(child)
            self._series_items.append(child)
        tree.expandAll()
        tree.blockSignals(False)
        self._set_enabled(bool(self.series))

    def series_count(self) -> int:
        return len(self.series)

    def select_index(self, index: int) -> None:
        """Select series ``index`` in the tree (and show it)."""
        if 0 <= index < len(self._series_items):
            self.series_tree.setCurrentItem(self._series_items[index])

    def _on_tree_item(self, item: QTreeWidgetItem | None, _previous=None) -> None:
        if item is None:
            return
        index = item.data(0, Qt.ItemDataRole.UserRole)
        if index is not None:
            self.select_series(int(index))

    def _thumbnail_array(self, s: Series) -> np.ndarray | None:
        if s.frames is None:
            return None
        try:
            pix = render_frame(
                s, s.num_frames // 2, resolve_window(s, "dicom") if not s.is_color else None, mask=self.hide_text
            )
            img = to_pil(pix, s.pixel_aspect)
            img.thumbnail((64, 64))
            return np.asarray(img)
        except Exception:  # noqa: BLE001 - a thumbnail is never worth an error dialog
            return None

    def _icon(self, arr: np.ndarray | None) -> QIcon:
        if arr is None:
            return self.style().standardIcon(QStyle.StandardPixmap.SP_MediaPlay)
        return QIcon(QPixmap.fromImage(to_qimage(arr)))

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        paths = [Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.open_paths(paths)

    # ----------------------------------------------------------------- selection & display

    @property
    def state(self) -> ViewState:
        return self.state_for(self.current_idx)

    def state_for(self, idx: int) -> ViewState:
        """Display state of series ``idx``, created on first use with the modality's colour map."""
        st = self.states.get(idx)
        if st is None:
            series = self.series[idx] if 0 <= idx < len(self.series) else None
            st = ViewState(colormap=default_colormap(series.modality) if series and not series.is_color else "gray")
            self.states[idx] = st
        return st

    def select_series(self, row: int) -> None:
        if row < 0 or row >= len(self.series):
            return
        self.transport.pause()
        self.current_idx = row
        base = self.series[row]
        if base.frames is None:
            self.view.clear()
            self.run_task(base.ensure_decoded, lambda _: self._show_series(), tr("Decoding video…"))
            return
        self._show_series()

    def _show_series(self) -> None:
        base = self.series[self.current_idx]
        st = self.state
        self.plane_combo.blockSignals(True)
        self.plane_combo.clear()
        for plane in available_planes(base):
            self.plane_combo.addItem(tr(plane), plane)
        self.plane_combo.setCurrentIndex(max(0, self.plane_combo.findData(st.plane)))
        self.plane_combo.blockSignals(False)
        self._activate_plane(st.plane)

    def _activate_plane(self, plane: str) -> None:
        base = self.series[self.current_idx]
        key = (self.current_idx, plane)
        if plane == "acquired":
            s = base
        else:
            if key not in self.reformats:
                self.reformats[key] = reformat(base, plane)
            s = self.reformats[key]
        self.current = s
        st = self.state
        st.plane = plane
        if st.window is None and not s.is_color:
            st.window = resolve_window(s, st.preset)
        gray = not s.is_color
        self._sync_view_widgets(s)
        for wdg in (self.preset_combo, self.center_spin, self.width_spin, self.invert_cb, self.colormap_combo):
            wdg.setEnabled(gray)
        self.preset_combo.setCurrentIndex(max(0, self.preset_combo.findData(st.preset)))
        self._sync_window_widgets()
        self.invert_cb.blockSignals(True)
        self.invert_cb.setChecked(s.invert if st.invert is None else st.invert)
        self.invert_cb.blockSignals(False)
        self._fill_info(s)
        self.view._auto_fit = True
        start = min(st.frame, s.num_frames - 1) if plane == "acquired" else s.num_frames // 2
        self.transport.configure(s.num_frames, s.fps or DEFAULT_FPS[s.kind], start)
        self.set_frame(start, force=True)

    def _sync_window_widgets(self) -> None:
        w = self.state.window
        for sp, v in ((self.center_spin, w[0] if w else 0), (self.width_spin, w[1] if w else 1)):
            sp.blockSignals(True)
            sp.setValue(v)
            sp.blockSignals(False)

    def set_frame(self, index: int, force: bool = False) -> None:
        s = self.current
        if s is None or s.frames is None:
            return
        index = max(0, min(int(index), s.num_frames - 1))
        if index == self.state.frame and not force and not self.view.item.pixmap().isNull():
            return
        self.state.frame = index
        self.transport.set_index(index)
        self.refresh_view()

    def refresh_view(self) -> None:
        s, st = self.current, self.state
        if s is None or s.frames is None:
            return
        pix = render_frame(s, st.frame, st.window, st.invert, mask=self.hide_text, **self._view_kwargs(s))
        self.view.set_image(to_qimage(pix), s.pixel_aspect)
        self.view.set_outlines(s.hide_regions if st.plane == "acquired" else [])
        self.layouts.update()
        key = (st.window, st.invert, self.hide_text, tuple(s.hide_regions), st.view_options())
        if key != getattr(self, "_preview_key", None):
            self._preview_key = key
            self.transport.invalidate_previews()

    @staticmethod
    def qimage(pixels) -> QImage:
        return to_qimage(pixels)

    def view_kwargs_for_reformat(self) -> dict:
        """Display options of the current series, for its MPR views (no masks: other planes)."""
        return self._view_kwargs(self.current) if self.current is not None else {}

    def set_layout(self, mode: str) -> None:
        if mode == "MPR" and not self.layouts._mpr_possible():
            _message(self, QMessageBox.Icon.Information, tr("The 3-plane view needs a volume in its acquired plane."))
            mode = "single"
        self.layout_combo.blockSignals(True)
        self.layout_combo.setCurrentIndex(max(0, self.layout_combo.findData(mode)))
        self.layout_combo.blockSignals(False)
        self.layouts.set_mode(mode)

    @property
    def hide_text(self) -> bool:
        """Black out burned-in text on screen (ultrasound with known image regions)."""
        return not self.settings.show_burned_text

    def _preview(self, index: int) -> QImage | None:
        """Thumbnail of ``index`` with the current window, for the slider hover preview."""
        s, st = self.current, self.state
        if s is None or s.frames is None:
            return None
        img = to_pil(
            render_frame(s, index, st.window, st.invert, mask=self.hide_text, **self._view_kwargs(s)), s.pixel_aspect
        )
        img.thumbnail((PREVIEW_SIZE, PREVIEW_SIZE))
        return to_qimage(np.asarray(img))

    def _fill_info(self, s: Series) -> None:
        rows = [
            (tr("Kind"), tr(s.kind)),
            (tr("Plane"), tr(s.plane)),
            (tr("Frames"), s.num_frames),
            (tr("Size"), f"{s.shape[1]} × {s.shape[0]}"),
        ]
        if s.spacing:
            rows.append((tr("Spacing (mm)"), " / ".join(f"{v:g}" for v in s.spacing)))
        if s.fps:
            rows.append((tr("Frame rate"), f"{s.fps:.2f}"))
        if s.default_window:
            rows.append((tr("Stored window"), f"C {s.default_window[0]:g} / W {s.default_window[1]:g}"))
        if s.mask_status == AVAILABLE:
            state = tr("hidden") if self.hide_text else tr("shown (can be hidden)")
            rows.append((tr("Burned-in text"), state))
        elif s.mask_status == UNAVAILABLE and not s.hide_regions:
            rows.append(
                (
                    tr("Burned-in text"),
                    tr("possible, cannot be hidden automatically: {reason}", reason=tr(s.mask_reason)),
                )
            )
        if s.hide_regions:
            rows.append((tr("Manual masks"), str(len(s.hide_regions))))
        skip = {"plane_axes", "rows", "columns", "frames", "study", "orientation_vectors", "patient_orientation"}
        rows += [
            (tr(k.replace("_", " ").capitalize()), v)
            for k, v in s.info.items()
            if k not in skip and v not in ("", None, [])
        ]
        self.info_table.setRowCount(len(rows))
        for i, (k, v) in enumerate(rows):
            self.info_table.setItem(i, 0, QTableWidgetItem(str(k)))
            self.info_table.setItem(i, 1, QTableWidgetItem(str(v)))
        self.info_table.resizeColumnToContents(0)

    # ----------------------------------------------------------------- window / plane / playback

    def _view_kwargs(self, s: Series) -> dict:
        v = self.state.view_options()
        return {"colormap": v.colormap, "slab": v.slab, "overlays": v.overlays}

    def _sync_view_widgets(self, s: Series) -> None:
        st = self.state
        volume = not s.is_color and s.kind == "volume" and s.num_frames > 1
        widgets = (self.colormap_combo, self.projection_combo, self.slab_spin, self.overlays_cb)
        for w in widgets:
            w.blockSignals(True)
        self.colormap_combo.setCurrentIndex(max(0, self.colormap_combo.findData(st.colormap)))
        self.projection_combo.setCurrentIndex(
            max(0, self.projection_combo.findData(st.projection if volume else "none"))
        )
        self.slab_spin.setValue(st.slab_mm)
        self.overlays_cb.setChecked(st.overlays)
        for w in widgets:
            w.blockSignals(False)
        self.projection_combo.setEnabled(volume)
        self.slab_spin.setEnabled(volume and st.projection != "none")
        self.overlays_cb.setEnabled(s.overlay_fn is not None)

    def _on_view_option(self, *_args) -> None:
        s = self.current
        if s is None:
            return
        st = self.state
        st.colormap = self.colormap_combo.currentData() or "gray"
        st.projection = self.projection_combo.currentData() or "none"
        st.slab_mm = self.slab_spin.value()
        st.overlays = self.overlays_cb.isChecked()
        self.slab_spin.setEnabled(self.projection_combo.isEnabled() and st.projection != "none")
        self.refresh_view()

    def _apply_preset(self, name: str) -> None:
        if self.current is None or self.current.is_color:
            return
        self.state.preset = name
        self.state.window = resolve_window(self.current, name)
        if self.preset_combo.currentData() != name:
            self.preset_combo.setCurrentIndex(self.preset_combo.findData(name))
        self._sync_window_widgets()
        self.refresh_view()

    def _on_window_spin(self) -> None:
        if self.current is None or self.current.is_color:
            return
        self.state.window = (self.center_spin.value(), max(1.0, self.width_spin.value()))
        self.refresh_view()

    def _on_window_drag(self, dx: float, dy: float) -> None:
        s, st = self.current, self.state
        if s is None or s.is_color or st.window is None:
            return
        c, w = st.window
        step = max(w, 1.0) / 256.0
        st.window = (c - dy * step, max(1.0, w + dx * step * 2))
        self._sync_window_widgets()
        self.refresh_view()

    def _on_invert(self, on: bool) -> None:
        if self.current is not None:
            self.state.invert = on
            self.refresh_view()

    def _on_plane(self, plane: str) -> None:
        if plane and self.current_idx >= 0:
            self.transport.pause()
            self._activate_plane(plane)

    def _on_hover(self, r: int, c: int) -> None:
        s = self.current
        if s is None or s.frames is None or r < 0:
            self.value_label.clear()
            return
        if self.hide_text and s.can_mask and not visible(s.shape, s.keep_regions, s.hide_regions)[r, c]:
            self.value_label.setText(f"x {c}  y {r}  ·  " + tr("hidden area"))
            return
        v = s.frames[self.state.frame][r, c]
        if s.is_color:
            text = f"RGB {tuple(int(x) for x in v)}"
        else:
            unit = " HU" if s.modality == "CT" else ""
            text = tr("value {v}", v=f"{float(v):g}{unit}")
        self.value_label.setText(f"x {c}  y {r}  ·  {text}")

    # ----------------------------------------------------------------- DICOM tags

    def show_tags(self) -> TagBrowser | None:
        if self.current_idx < 0 or not self.series:
            return None
        s = self.series[self.current_idx]
        files = [f for f in s.source_files if f.suffix.lower() not in (".nii", ".gz", ".nrrd", ".mha", ".mhd")]
        if not files or s.info.get("format") not in (None, "DICOM"):
            _message(self, QMessageBox.Icon.Information, tr("Tags are available for DICOM files only."))
            return None
        start = self.state.frame if len(files) == s.num_frames and self.state.plane == "acquired" else 0
        dlg = TagBrowser(self, files, start)
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dlg.show()
        return dlg

    # ----------------------------------------------------------------- DICOM anonymization

    def anonymize_dialog(self) -> None:
        if not self.series:
            return
        dlg = AnonymizeDialog(self, str(Path(self._last_dir) / "tomolux_anonymized"), len(self.series))
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        chosen = [self.series[self.current_idx]] if dlg.scope_current.isChecked() else list(self.series)
        self.run_anonymize(
            chosen, dlg.output(), dlg.secret(), dlg.options(), dlg.pixels.isChecked(), dlg.deface.isChecked()
        )

    def run_anonymize(
        self, chosen: list[Series], out: Path, salt: str, options, pixels: bool, deface: bool, wait: bool = False
    ) -> None:
        files: list[Path] = []
        masks: dict[Path, list] = {}
        for s in chosen:
            if s.info.get("format") not in (None, "DICOM"):
                continue
            for f in s.source_files:
                files.append(f)
                if s.hide_regions:
                    masks[f] = list(s.hide_regions)
        if not files:
            _message(self, QMessageBox.Icon.Information, tr("Tags are available for DICOM files only."))
            return

        def work(report):
            return anonymize_files(
                files,
                out,
                salt,
                options,
                mask_pixels=pixels,
                deface_volumes=deface,
                progress=report,
                per_file_masks=masks,
            )

        def done(results) -> None:
            self.last_anonymized = results
            errors = sum(r.status == "error" for r in results)
            unmasked = sum(r.status == "unmasked" for r in results)
            lines = [tr("{n} file(s) written to {path}", n=len(results) - errors, path=out)]
            if any(r.defaced for r in results):
                lines.append(
                    tr("{n} file(s) defaced (experimental: check them visually)", n=sum(r.defaced for r in results))
                )
            if unmasked:
                lines.append(tr("{n} file(s) may still contain burned-in text; check them before sharing", n=unmasked))
            if errors:
                lines.append(tr("{n} file(s) could not be anonymized (see the log)", n=errors))
            _message(self, QMessageBox.Icon.Information, "\n".join(lines))

        task = self.run_task(work, done, tr("Anonymizing…"), with_progress=True)
        if wait:
            task.wait()
            QApplication.processEvents()

    # ----------------------------------------------------------------- manual masks

    def _mask_target(self) -> Series | None:
        """Masks belong to the series in its acquired plane (pixel coordinates of the files)."""
        if self.current_idx < 0 or not self.series:
            return None
        if self.state.plane != "acquired":
            _message(self, QMessageBox.Icon.Information, tr("Masks can only be drawn in the acquired plane."))
            return None
        return self.series[self.current_idx]

    def add_mask(self, x0: int, y0: int, x1: int, y1: int) -> None:
        s = self._mask_target()
        if s is None:
            return
        s.hide_regions.append(normalize_rect((x0, y0, x1, y1), s.shape))
        self._masks_changed(s)

    def undo_mask(self) -> None:
        s = self._mask_target()
        if s is not None and s.hide_regions:
            s.hide_regions.pop()
            self._masks_changed(s)

    def clear_masks(self) -> None:
        s = self._mask_target()
        if s is not None and s.hide_regions:
            s.hide_regions.clear()
            self._masks_changed(s)

    def copy_masks_to_same_size(self) -> None:
        s = self._mask_target()
        if s is None:
            return
        n = 0
        for other in self.series:
            if other is not s and other.shape == s.shape:
                other.hide_regions = list(s.hide_regions)
                n += 1
        self._masks_changed(s)
        self.statusBar().showMessage(tr("Masks copied to {n} other series", n=n), 6000)

    def _masks_changed(self, s: Series) -> None:
        self._fill_info(s)
        self.refresh_view()
        self.transport.invalidate_previews()
        self._populate_thumbnails()

    # ----------------------------------------------------------------- export

    def save_frame(self) -> None:
        s = self.current
        if s is None:
            return
        name = f"{safe_name(s.label)}_{self.state.frame + 1:04d}.png"
        path, _ = QFileDialog.getSaveFileName(
            self, tr("Save frame"), str(Path(self._last_dir) / name), "PNG (*.png);;JPEG (*.jpg);;TIFF (*.tiff)"
        )
        if not path:
            return
        pix = render_frame(s, self.state.frame, self.state.window, self.state.invert, mask=self.settings.anonymize)
        to_pil(pix, s.pixel_aspect).save(path)
        self.statusBar().showMessage(tr("Saved {name}", name=Path(path).name), 5000)

    def export_dialog(self) -> None:
        if not self.series:
            return
        dlg = ExportDialog(
            self, len(self.series), str(Path(self._last_dir) / "tomolux_export"), anonymize=self.settings.anonymize
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        fmts = dlg.chosen_formats()
        if not fmts:
            _message(self, QMessageBox.Icon.Warning, tr("Choose at least one format."))
            return
        out = Path(dlg.outdir.text()).expanduser()
        opts = dict(
            scale=dlg.scale.value() or None,
            fps=dlg.fps.value() or None,
            fix_aspect=dlg.aspect.isChecked(),
            depth=dlg.depth_box.currentData(),
            video_codec=dlg.codec.currentData(),
            anonymize=dlg.anonymize.isChecked(),
            annotations=dlg.annotate.isChecked(),
        )
        if dlg.scope_current.isChecked():
            try:  # report impossible combinations before starting
                if self.current is not None:
                    plan_export(self.current, fmts, opts["depth"], opts["video_codec"])
            except ValueError as exc:
                _message(self, QMessageBox.Icon.Warning, str(exc))
                return
        jobs: list[tuple]
        if dlg.scope_current.isChecked():
            jobs = [(self.current, self.state.window, self.state.invert, dlg.profile_view or self.state.view_options())]
        else:
            jobs = [(s, None, None, dlg.profile_view) for s in self.series]
        self.run_export(jobs, fmts, out, opts)

    def run_export(self, jobs, fmts, out: Path, opts: dict, wait: bool = False) -> None:
        def work():
            written: list[Path] = []
            notes: list[str] = []
            for job in jobs:
                s, win, inv = job[:3]
                view = job[3] if len(job) > 3 else None
                try:
                    written += export_series(s, out, fmts, window=win, invert=inv, notes=notes, view=view, **opts)
                except ValueError as exc:  # e.g. a format that cannot hold this depth
                    notes.append(f"{s.label}: {exc}")
            return written, notes

        def done(result):
            paths, notes = result
            self.statusBar().showMessage(tr("Exported {n} file(s) to {path}", n=len(paths), path=out), 8000)
            self.last_export = paths
            if notes:
                _message(self, QMessageBox.Icon.Information, "\n".join(notes))

        task = self.run_task(work, done, tr("Exporting…"))
        if wait:
            task.wait()
            QApplication.processEvents()

    def about(self) -> None:
        from ..terms import terms_paragraphs

        paragraphs = [
            tr("Viewer and converter for medical imaging files."),
            f"<b>{disclaimer()}.</b> "
            + tr("Images may be resampled, windowed and compressed; they are for viewing, teaching and sharing only."),
            tr("Everything runs locally: no data leaves this computer."),
            tr(
                "Exported files contain no DICOM metadata. With anonymization on (Settings), text burned "
                "into ultrasound images is blacked out when the file records its image regions."
            ),
            tr("Open-source components and their licenses: see THIRD_PARTY_NOTICES.md."),
            *terms_paragraphs()[1:],
        ]
        QMessageBox.about(
            self,
            tr("About Tomolux"),
            f"<b>Tomolux {__version__}</b><br><i>{tr('medical image viewer and converter')}</i><br><br>"
            + "<br><br>".join(paragraphs),
        )

    # ----------------------------------------------------------------- settings

    def open_settings(self) -> None:
        dlg = SettingsDialog(self, self.settings)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.apply_settings(dlg.result_settings())

    def apply_settings(self, new: Settings) -> MainWindow:
        """Store ``new``; a language change rebuilds the window with the series still loaded."""
        old_language = self.settings.language
        self.settings = new
        save_settings(new)
        if new.language != old_language:
            apply_language(new.language)
            return self._rebuild()
        if self.current is not None:
            self._fill_info(self.current)
            self.refresh_view()
            self._populate_thumbnails()
        return self

    def _populate_thumbnails(self) -> None:
        for item, s in zip(self._series_items, self.series, strict=True):
            item.setIcon(0, self._icon(self._thumbnail_array(s)))

    def _rebuild(self) -> MainWindow:
        new = MainWindow(self.settings)
        new.setGeometry(self.geometry())
        new.series, new.states, new.reformats = self.series, self.states, self.reformats
        new._last_dir = self._last_dir
        new._populate_list()
        row = self.current_idx
        _WINDOWS.append(new)
        new.show()
        if row >= 0:
            new.select_index(row)
        self.close()
        if self in _WINDOWS:
            _WINDOWS.remove(self)
        return new

    def closeEvent(self, event) -> None:  # noqa: N802
        self.transport.pause()
        self.wait_for_tasks()
        super().closeEvent(event)


def main(argv: list[str] | None = None, language: str | None = None) -> int:
    argv = sys.argv if argv is None else argv
    if "--self-test" in argv:  # used to verify the standalone app
        from ..selftest import run

        return 0 if run(gui=True) else 1
    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName("Tomolux")
    settings = load_settings()
    if language:  # --lang on the command line wins for this session
        settings.language = language
    apply_language(settings.language)
    from ..terms import TERMS_VERSION

    if settings.accepted_terms != TERMS_VERSION:
        if not accept_terms():
            return 0
        settings.accepted_terms = TERMS_VERSION
        save_settings(settings)
    win = MainWindow(settings)
    _WINDOWS.append(win)
    win.show()
    paths = [Path(a) for a in argv[1:] if not a.startswith("-")]
    if paths:
        win.open_paths(paths)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

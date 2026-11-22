"""Multi-view layouts for the player: side-by-side comparison and 3-plane MPR.

``LayoutController`` owns the secondary viewports and keeps them in step with the main
view of ``MainWindow`` (frame, window, crosshair). The main view stays the one that the
transport bar, tools and exports refer to.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLabel, QSplitter, QVBoxLayout, QWidget

from ..i18n import N_, tr
from ..model import Series
from ..reformat import mpr_planes, reformat
from ..render import render_frame, resolve_window

if TYPE_CHECKING:
    from .app import ImageView, MainWindow

LAYOUTS = (N_("single"), N_("compare"), N_("MPR"))


def sync_index(index: int, n_from: int, n_to: int) -> int:
    """Same relative position in a series with a different number of frames."""
    if n_to <= 1 or n_from <= 1:
        return 0
    return int(round(index / (n_from - 1) * (n_to - 1)))


class Viewport(QWidget):
    """A secondary image view with a one-line header."""

    def __init__(self, view: ImageView, title: str = ""):
        super().__init__()
        self.view = view
        self.title = QLabel(title)
        self.title.setStyleSheet("color: gray; padding: 2px;")
        self.header = QHBoxLayout()
        self.header.setContentsMargins(4, 0, 4, 0)
        self.header.addWidget(self.title, 1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addLayout(self.header)
        lay.addWidget(view, 1)
        self.series: Series | None = None
        self.index = 0


class LayoutController:
    def __init__(self, win: MainWindow, view_factory):
        self.win = win
        self.mode = "single"
        self.split = QSplitter(Qt.Orientation.Horizontal)
        self.side = QSplitter(Qt.Orientation.Vertical)
        # compare viewport: series chooser + sync switch
        self.compare = Viewport(view_factory())
        self.compare_combo = QComboBox()
        self.compare_combo.currentIndexChanged.connect(self._compare_changed)
        self.sync_cb = QCheckBox(tr("Sync"))
        self.sync_cb.setChecked(True)
        self.sync_cb.setToolTip(tr("Scroll both series together (same relative position)"))
        self.compare.header.addWidget(self.compare_combo, 2)
        self.compare.header.addWidget(self.sync_cb)
        # MPR viewports
        self.mpr_a = Viewport(view_factory())
        self.mpr_b = Viewport(view_factory())
        self.cursor = (0, 0, 0)  # slice k, row r, column c in the acquired volume
        self._cursor_owner: Series | None = None
        for vp in (self.compare, self.mpr_a, self.mpr_b):
            self.side.addWidget(vp)
            vp.view.frame_step.connect(lambda d, v=vp: self._step(v, d))
            vp.view.window_drag.connect(lambda dx, dy, v=vp: self._window_drag(v, dx, dy))
        self.mpr_a.view.clicked.connect(lambda r, c: self._mpr_click("a", r, c))
        self.mpr_b.view.clicked.connect(lambda r, c: self._mpr_click("b", r, c))
        win.view.clicked.connect(self._main_click)
        self.side.hide()

    def build(self, main: QWidget) -> QSplitter:
        self.split.addWidget(main)
        self.split.addWidget(self.side)
        self.split.setStretchFactor(0, 3)
        self.split.setStretchFactor(1, 2)
        return self.split

    # ------------------------------------------------------------------ layout

    def set_mode(self, mode: str) -> None:
        if mode == "MPR" and not self._mpr_possible():
            mode = "single"
        self.mode = mode
        self.compare.setVisible(mode == "compare")
        self.mpr_a.setVisible(mode == "MPR")
        self.mpr_b.setVisible(mode == "MPR")
        self.side.setVisible(mode != "single")
        if mode != "single":
            total = max(400, self.split.width())
            self.split.setSizes([int(total * 0.55), int(total * 0.45)])
            if mode == "MPR":
                half = max(200, self.side.height()) // 2
                self.side.setSizes([0, half, half])
        if mode == "compare":
            self.refresh_series_list()
        if mode == "MPR":
            self._cursor_owner = None
        self.update()
        QTimer.singleShot(0, self._fit_all)  # fit once the splitter has laid the views out

    def _fit_all(self) -> None:
        for vp in (self.compare, self.mpr_a, self.mpr_b):
            if vp.isVisible():
                vp.view.fit()

    def _mpr_possible(self) -> bool:
        w = self.win
        return (
            w.current_idx >= 0
            and w.state.plane == "acquired"
            and w.current is not None
            and mpr_planes(w.current) is not None
        )

    def refresh_series_list(self) -> None:
        combo = self.compare_combo
        combo.blockSignals(True)
        previous = combo.currentData()
        combo.clear()
        for i, s in enumerate(self.win.series):
            combo.addItem(f"{s.label} · {s.modality or s.info.get('format', '')}", i)
        current = self.win.current_idx
        if previous is not None and previous < combo.count() and (previous != current or combo.count() == 1):
            combo.setCurrentIndex(previous)
        else:  # default: the series after the current one, never the current one itself
            combo.setCurrentIndex((max(current, 0) + 1) % max(1, combo.count()))
        combo.blockSignals(False)
        self._compare_changed()

    # ------------------------------------------------------------------ rendering

    def update(self) -> None:
        """Re-render secondary views after the main view changed."""
        if self.mode != "MPR":
            self.win.view.set_crosshair(None)
        if self.mode == "compare":
            self._render_compare()
        elif self.mode == "MPR":
            if not self._mpr_possible():
                self.win.set_layout("single")
                return
            s = self.win.current
            assert s is not None
            k, r, c = self.cursor
            if self._cursor_owner is not s:  # another series: start from its centre
                self._cursor_owner = s
                r, c = s.shape[0] // 2, s.shape[1] // 2
            self.cursor = (self.win.state.frame, r, c)
            self._render_mpr()
        else:
            self.win.view.set_crosshair(None)

    def _compare_changed(self, *_args) -> None:
        idx = self.compare_combo.currentData()
        self.compare.series = self.win.series[idx] if idx is not None and idx < len(self.win.series) else None
        if self.compare.series is not None and self.compare.series.frames is None:
            try:
                self.compare.series.ensure_decoded()
            except Exception:  # noqa: BLE001 - e.g. a video too large to load
                self.compare.series = None
        self._render_compare(follow=True)
        self.compare.view.fit()

    def _compare_state(self):
        idx = self.compare_combo.currentData()
        return self.win.states.setdefault(idx, type(self.win.state)())

    def _render_compare(self, follow: bool = True) -> None:
        vp, s = self.compare, self.compare.series
        if s is None:
            vp.view.clear()
            return
        main = self.win.current
        if follow and self.sync_cb.isChecked() and main is not None:
            vp.index = sync_index(self.win.state.frame, main.num_frames, s.num_frames)
        vp.index = max(0, min(vp.index, s.num_frames - 1))
        st = self._compare_state()
        if st.window is None and not s.is_color:
            st.window = resolve_window(s, st.preset)
        pix = render_frame(s, vp.index, st.window, st.invert, mask=self.win.hide_text)
        vp.view.set_image(self.win.qimage(pix), s.pixel_aspect)
        vp.view.set_outlines(s.hide_regions)
        vp.title.setText(f"{vp.index + 1} / {s.num_frames}")

    def _mpr_series(self) -> tuple[Series, Series] | None:
        w = self.win
        base = w.series[w.current_idx]
        planes = mpr_planes(base)
        if planes is None:
            return None
        out = []
        for plane in planes:
            key = (w.current_idx, plane)
            if key not in w.reformats:
                w.reformats[key] = reformat(base, plane)
            out.append(w.reformats[key])
        return out[0], out[1]

    def _render_mpr(self) -> None:
        pair = self._mpr_series()
        if pair is None:
            return
        a, b = pair
        base = self.win.current
        assert base is not None
        n = base.num_frames
        k, r, c = self.cursor
        st = self.win.state
        kwargs = self.win.view_kwargs_for_reformat()
        for vp, s, index, plane in ((self.mpr_a, a, r, a.plane), (self.mpr_b, b, c, b.plane)):
            vp.series, vp.index = s, max(0, min(index, s.num_frames - 1))
            pix = render_frame(s, vp.index, st.window, st.invert, **kwargs)
            vp.view.set_image(self.win.qimage(pix), s.pixel_aspect)
            vp.title.setText(f"{tr(plane)}  {vp.index + 1} / {s.num_frames}")
        # crosshairs: main (x=c, y=r); A (x=c, y=n-1-k); B (x=r, y=n-1-k)
        self.win.view.set_crosshair((c, r))
        self.mpr_a.view.set_crosshair((c, n - 1 - k))
        self.mpr_b.view.set_crosshair((r, n - 1 - k))

    # ------------------------------------------------------------------ interaction

    def _main_click(self, row: int, col: int) -> None:
        if self.mode == "MPR":
            self.cursor = (self.win.state.frame, row, col)
            self._render_mpr()

    def _mpr_click(self, which: str, row: int, col: int) -> None:
        base = self.win.current
        if base is None:
            return
        n = base.num_frames
        k, r, c = self.cursor
        k = n - 1 - row
        if which == "a":
            c = col
        else:
            r = col
        self.cursor = (k, r, c)
        self.win.transport.step(k - self.win.state.frame)  # moves the main view, which re-renders us

    def _step(self, vp: Viewport, delta: int) -> None:
        if self.mode == "compare" and vp is self.compare:
            if self.sync_cb.isChecked():
                self.win.transport.step(delta)
            else:
                vp.index += delta
                self._render_compare(follow=False)
        elif self.mode == "MPR" and vp in (self.mpr_a, self.mpr_b) and vp.series is not None:
            k, r, c = self.cursor
            if vp is self.mpr_a:
                r = max(0, min(r + delta, vp.series.num_frames - 1))
            else:
                c = max(0, min(c + delta, vp.series.num_frames - 1))
            self.cursor = (k, r, c)
            self._render_mpr()

    def _window_drag(self, vp: Viewport, dx: float, dy: float) -> None:
        if self.mode == "compare" and vp.series is not None and not vp.series.is_color:
            st = self._compare_state()
            if st.window is not None:
                c, w = st.window
                step = max(w, 1.0) / 256.0
                st.window = (c - dy * step, max(1.0, w + dx * step * 2))
                self._render_compare(follow=False)
        else:  # MPR views share the main window
            self.win._on_window_drag(dx, dy)

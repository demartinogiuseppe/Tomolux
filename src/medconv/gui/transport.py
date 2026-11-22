"""Playback controls for cine loops, videos and slice stacks.

TransportBar knows only a frame count, a frame rate and the current index; it asks
for frames through ``frame_requested`` and for hover previews through a callback, so it
can be tested and reused independently of the series model.
"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable

from PySide6.QtCore import QElapsedTimer, QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QImage, QPixmap, QTransform
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QSlider,
    QStyle,
    QStyleOptionSlider,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..i18n import tr

SPEEDS = (0.25, 0.5, 1.0, 2.0, 4.0)
PREVIEW_SIZE = 160


def format_time(seconds: float) -> str:
    m, s = divmod(max(0.0, seconds), 60)
    return f"{int(m):02d}:{s:05.2f}"


class PreviewPopup(QFrame):
    """Small floating thumbnail shown above the slider while hovering."""

    def __init__(self, parent: QWidget):
        super().__init__(parent, Qt.WindowType.ToolTip)
        self.setFrameShape(QFrame.Shape.Box)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(2)
        self.image = QLabel()
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.caption = QLabel()
        self.caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.image)
        lay.addWidget(self.caption)

    def show_at(self, global_pos: QPoint, image: QImage | None, caption: str) -> None:
        if image is not None:
            self.image.setPixmap(QPixmap.fromImage(image))
            self.image.show()
        else:
            self.image.hide()
        self.caption.setText(caption)
        self.adjustSize()
        self.move(global_pos.x() - self.width() // 2, global_pos.y() - self.height() - 12)
        self.show()


class ScrubSlider(QSlider):
    """Slider that jumps where clicked, follows drags live, and previews on hover."""

    hovered = Signal(int, QPoint)  # frame index, global position
    left = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setTracking(True)
        self.setMouseTracking(True)
        self.setPageStep(10)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # arrow keys belong to the main window
        self.setMinimumHeight(26)

    def value_at(self, x: float) -> int:
        opt = QStyleOptionSlider()
        self.initStyleOption(opt)
        groove = self.style().subControlRect(
            QStyle.ComplexControl.CC_Slider, opt, QStyle.SubControl.SC_SliderGroove, self
        )
        handle = self.style().subControlRect(
            QStyle.ComplexControl.CC_Slider, opt, QStyle.SubControl.SC_SliderHandle, self
        )
        span = max(1, groove.width() - handle.width())
        pos = int(x - groove.x() - handle.width() / 2)
        return QStyle.sliderValueFromPosition(self.minimum(), self.maximum(), pos, span, opt.upsideDown)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.setValue(self.value_at(event.position().x()))
            self.setSliderDown(True)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        index = self.value_at(event.position().x())
        if self.isSliderDown():
            self.setValue(index)
        self.hovered.emit(index, self.mapToGlobal(event.position().toPoint()))
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.isSliderDown():
            self.setSliderDown(False)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.left.emit()
        super().leaveEvent(event)

    def wheelEvent(self, event) -> None:  # noqa: N802
        step = 1 if event.angleDelta().y() < 0 else -1
        self.setValue(self.value() + step)
        event.accept()


class TransportBar(QWidget):
    """⏮ ⏪ ◀ ▶/⏸ ⏹ ⏩ ⏭ · loop · speed · fps · scrub slider with hover preview."""

    frame_requested = Signal(int)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._count = 0
        self._index = 0
        self._direction = 0  # -1 reverse, 0 paused, +1 forward
        self._position = 0.0  # fractional frame position while playing
        self._clock = QElapsedTimer()
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        self._preview_fn: Callable[[int], QImage | None] | None = None
        self._preview_cache: OrderedDict[int, QImage | None] = OrderedDict()
        st = self.style()

        def button(icon, tip, slot, checkable=False, repeat=False) -> QToolButton:
            b = QToolButton()
            b.setIcon(icon if isinstance(icon, QIcon) else st.standardIcon(icon))
            b.setToolTip(tip)
            b.setAutoRaise(True)
            b.setIconSize(QSize(24, 24))
            b.setMinimumSize(34, 32)
            b.setCheckable(checkable)
            if repeat:
                b.setAutoRepeat(True)
                b.setAutoRepeatDelay(350)
                b.setAutoRepeatInterval(60)
            b.clicked.connect(slot)
            return b

        play_icon = st.standardIcon(QStyle.StandardPixmap.SP_MediaPlay)
        reverse_icon = QIcon(play_icon.pixmap(32, 32).transformed(QTransform().scale(-1, 1)))
        self._play_icon = play_icon
        self._reverse_icon = reverse_icon
        self._pause_icon = st.standardIcon(QStyle.StandardPixmap.SP_MediaPause)

        self.first_btn = button(QStyle.StandardPixmap.SP_MediaSkipBackward, tr("First frame (Home)"), self.first)
        self.back_btn = button(
            QStyle.StandardPixmap.SP_MediaSeekBackward,
            tr("Previous frame (←), hold to repeat"),
            lambda: self.step(-1),
            repeat=True,
        )
        self.reverse_btn = button(reverse_icon, tr("Play backwards (J)"), self.toggle_reverse)
        self.play_btn = button(play_icon, tr("Play / pause (Space, L / K)"), self.toggle_play)
        self.stop_btn = button(QStyle.StandardPixmap.SP_MediaStop, tr("Stop and rewind to the first frame"), self.stop)
        self.fwd_btn = button(
            QStyle.StandardPixmap.SP_MediaSeekForward,
            tr("Next frame (→), hold to repeat"),
            lambda: self.step(1),
            repeat=True,
        )
        self.last_btn = button(QStyle.StandardPixmap.SP_MediaSkipForward, tr("Last frame (End)"), self.last)
        self.loop_btn = button(QStyle.StandardPixmap.SP_BrowserReload, tr("Loop"), lambda: None, checkable=True)
        self.loop_btn.setChecked(True)

        self.speed = QComboBox()
        self.speed.addItems([f"{s:g}×" for s in SPEEDS])
        self.speed.setCurrentIndex(SPEEDS.index(1.0))
        self.speed.setToolTip(tr("Playback speed"))
        self.speed.currentIndexChanged.connect(self._restart_clock)
        self.fps = QDoubleSpinBox()
        self.fps.setRange(0.1, 240)
        self.fps.setValue(15)
        self.fps.setSuffix(" fps")
        self.fps.setToolTip(tr("Frame rate (from the file when known)"))
        self.fps.valueChanged.connect(self._restart_clock)

        self.slider = ScrubSlider()
        self.slider.valueChanged.connect(self._on_slider)
        self.slider.hovered.connect(self._on_hover)
        self.slider.left.connect(self._hide_preview)
        self.slider.sliderReleased.connect(self._hide_preview)
        self.popup = PreviewPopup(self)
        self.popup.hide()

        self.frame_label = QLabel("–")
        self.frame_label.setMinimumWidth(80)
        self.frame_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.time_label = QLabel("")
        self.time_label.setMinimumWidth(120)
        self.time_label.setStyleSheet("color: gray;")

        top = QHBoxLayout()
        top.setContentsMargins(4, 0, 4, 0)
        top.addWidget(self.slider, 1)
        top.addWidget(self.frame_label)
        controls = QHBoxLayout()
        controls.setContentsMargins(4, 0, 4, 2)
        for w in (
            self.first_btn,
            self.back_btn,
            self.reverse_btn,
            self.play_btn,
            self.stop_btn,
            self.fwd_btn,
            self.last_btn,
        ):
            controls.addWidget(w)
        controls.addSpacing(12)
        controls.addWidget(self.loop_btn)
        controls.addWidget(self.speed)
        controls.addWidget(self.fps)
        controls.addStretch(1)
        controls.addWidget(self.time_label)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 0)
        lay.setSpacing(0)
        lay.addLayout(top)
        lay.addLayout(controls)

    # ------------------------------------------------------------------ setup

    def configure(self, count: int, fps: float, index: int = 0) -> None:
        """New series: frame count, frame rate and starting frame."""
        self.pause()
        self._count = max(0, count)
        self._preview_cache.clear()
        self.slider.blockSignals(True)
        self.slider.setRange(0, max(0, count - 1))
        self.slider.blockSignals(False)
        self.fps.blockSignals(True)
        self.fps.setValue(fps)
        self.fps.blockSignals(False)
        multi = count > 1
        for w in (
            self.first_btn,
            self.back_btn,
            self.reverse_btn,
            self.play_btn,
            self.stop_btn,
            self.fwd_btn,
            self.last_btn,
            self.slider,
            self.loop_btn,
            self.speed,
            self.fps,
        ):
            w.setEnabled(multi)
        self.set_index(index)

    def set_preview_provider(self, fn: Callable[[int], QImage | None] | None) -> None:
        self._preview_fn = fn
        self._preview_cache.clear()

    def invalidate_previews(self) -> None:
        """Drop cached hover thumbnails (e.g. after a window/level change)."""
        self._preview_cache.clear()

    def set_index(self, index: int) -> None:
        """Reflect the displayed frame (does not emit frame_requested)."""
        if self._count == 0:
            self.frame_label.setText("–")
            self.time_label.clear()
            return
        self._index = max(0, min(index, self._count - 1))
        if self._direction == 0:
            self._position = float(self._index)
        self.slider.blockSignals(True)
        self.slider.setValue(self._index)
        self.slider.blockSignals(False)
        self.frame_label.setText(f"{self._index + 1} / {self._count}")
        rate = self.fps.value()
        self.time_label.setText(f"{format_time(self._index / rate)} / {format_time(self._count / rate)}")

    @property
    def index(self) -> int:
        return self._index

    @property
    def direction(self) -> int:
        return self._direction

    @property
    def rate(self) -> float:
        return self.fps.value() * SPEEDS[self.speed.currentIndex()]

    # ------------------------------------------------------------------ actions

    def _request(self, index: int) -> None:
        if self._count:
            self.frame_requested.emit(max(0, min(int(index), self._count - 1)))

    def step(self, delta: int) -> None:
        self.pause()
        self._request(self._index + delta)

    def first(self) -> None:
        self.pause()
        self._request(0)

    def last(self) -> None:
        self.pause()
        self._request(self._count - 1)

    def stop(self) -> None:
        self.pause()
        self._request(0)

    def play(self, direction: int = 1) -> None:
        if self._count < 2:
            return
        # at the end of the clip, "play" starts over instead of doing nothing
        if direction > 0 and self._index >= self._count - 1:
            self._request(0)
        elif direction < 0 and self._index <= 0:
            self._request(self._count - 1)
        self._direction = direction
        self._position = float(self._index)
        self._restart_clock()
        self._timer.start()
        self._update_buttons()

    def pause(self) -> None:
        self._direction = 0
        self._timer.stop()
        self._update_buttons()

    def toggle_play(self) -> None:
        self.pause() if self._direction > 0 else self.play(1)

    def toggle_reverse(self) -> None:
        self.pause() if self._direction < 0 else self.play(-1)

    # ------------------------------------------------------------------ internals

    def _update_buttons(self) -> None:
        self.play_btn.setIcon(self._pause_icon if self._direction > 0 else self._play_icon)
        self.reverse_btn.setIcon(self._pause_icon if self._direction < 0 else self._reverse_icon)

    def _restart_clock(self) -> None:
        self._clock.restart()
        self._timer.setInterval(max(10, round(1000.0 / self.rate)))

    def _tick(self) -> None:
        """Advance by elapsed time, so the speed is right even if rendering is slow."""
        elapsed = self._clock.restart() / 1000.0
        self._position += self._direction * elapsed * self.rate
        target = round(self._position)
        if target >= self._count or target < 0:
            if self.loop_btn.isChecked():
                self._position %= self._count
                target = int(self._position) % self._count
            else:
                target = self._count - 1 if target >= self._count else 0
                self._request(target)
                self.pause()
                return
        if target != self._index:
            self._request(target)

    def _on_slider(self, value: int) -> None:
        if self._direction:
            self._position = float(value)  # dragging while playing moves the play head
        self._request(value)

    def _on_hover(self, index: int, pos: QPoint) -> None:
        if self._count < 2:
            return
        image = None
        if self._preview_fn is not None:
            if index not in self._preview_cache:
                self._preview_cache[index] = self._preview_fn(index)
                while len(self._preview_cache) > 64:
                    self._preview_cache.popitem(last=False)
            image = self._preview_cache[index]
        caption = f"{index + 1} / {self._count}  ·  {format_time(index / self.fps.value())}"
        self.popup.show_at(pos, image, caption)

    def _hide_preview(self) -> None:
        if not self.slider.isSliderDown():
            self.popup.hide()

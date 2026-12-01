"""The band under a tilt series image: the frame ruler, its readout and its one line of exceptions."""
from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import QLabel, QSlider, QWidget

from tomography_session_browser.presentation.design_tokens import CANVAS_CHROME, RADIUS_CONTROL, TYPE_CAPTION
from tomography_session_browser.presentation.frame_axis import (
    FrameAxis, FrameView, nearest_frame, numbers_that_fit, thinned,
)

FRAME_KEYS = "Use Left or Right, or Page Down or Page Up, to move one frame"

BAND_HEIGHT_PX = 52
#: From the band's edge to the ruler's first tick, and from its last tick to the readout.
RULER_INSET_PX = 24
RULER_GAP_PX = 30
READOUT_INSET_PX = 14
#: A shorter ruler gives its line of numbers to the readout.
MIN_RULER_PX = 120
NARROW_RULER_INSET_PX = 20
#: From the ruler widget's edge to its first tick: the focus outline goes round the numbers.
TICK_INSET_PX = 20
NARROW_TICK_INSET_PX = 16

TRACK_Y = 15.0  # In the ruler; the band's readout has the same centre line.
RULER_TOP_PX = 4
TRACK_HEIGHT = 2.0
TICK_HEIGHT = 8.0
ZERO_HEIGHT = 16.0
HANDLE_SIZE = 16.0
BAR_WIDTH, BAR_HEIGHT = 3.0, 20.0
NUMBERS_TOP = 23.0
NUMBERS_INSET = 3.0  # Clear of the focus outline.

TIP_HEIGHT_PX = 24
TIP_PADDING_PX = 17
TIP_GAP_PX = 6
TIP_EDGE_PX = 4


class FrameRuler(QSlider):
    """The frames of one stack, spaced by angle or by number; its value is the requested frame.

    It stays a slider for the keyboard and for accessibility. The stock mouse
    handling maps by equal steps, so press, move and release are its own: the
    nearest tick always wins, also in a gap and on the handle.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setObjectName("frameScrubber")
        self.setMinimum(0)
        self.setMouseTracking(True)
        self.setAccessibleName("Tilt-series frame")
        self.setAccessibleDescription(f"Select a tilt-series frame. {FRAME_KEYS}.")
        self.axis = FrameAxis(0)
        self.view = FrameView(self.axis)
        self.narrow = False
        #: The frame that a click selects, or None. ``hover_changed`` shows its tip.
        self.hover: int | None = None
        self.hover_changed: Callable[[], None] = lambda: None
        self.numbers_font = QFont(self.font())
        self.kept: tuple[FrameAxis, float, list[int]] | None = None

    # ------------------------------------------------------------------ state

    def set_axis(self, axis: FrameAxis) -> None:
        if axis is not self.axis:
            self.axis = axis
            self.set_hover(None)
            self.update()

    def set_view(self, view: FrameView) -> None:
        if view != self.view:
            self.view = view
            self.update()

    def set_narrow(self, narrow: bool) -> None:
        if narrow != self.narrow:
            self.narrow = narrow
            self.update()

    def set_hover(self, index: int | None) -> None:
        if index != self.hover:
            self.hover = index
            self.update()
            self.hover_changed()

    # ------------------------------------------------------------------ geometry

    def has_ticks(self) -> bool:
        return bool(self.axis.positions) and len(self.axis.positions) == self.maximum() + 1

    def track_left(self) -> float:
        return NARROW_TICK_INSET_PX if self.narrow else TICK_INSET_PX

    def track_width(self) -> float:
        return max(0.0, self.width() - 2 * self.track_left())

    def x_at(self, position: float) -> float:
        return self.track_left() + position * self.track_width()

    def frame_x(self, index: int) -> float:
        return self.x_at(self.axis.positions[index])

    def frame_at(self, x: float) -> int:
        return nearest_frame([self.x_at(position) for position in self.axis.positions], x)

    def tick_frames(self) -> list[int]:
        """The frames whose ticks are painted at this width."""

        width = self.track_width()
        if self.kept is None or self.kept[0] is not self.axis or self.kept[1] != width:
            self.kept = (self.axis, width, thinned([position * width for position in self.axis.positions]))
        return self.kept[2]

    def painted_ticks(self, ratio: float) -> list[int]:
        """The ticks painted at device-pixel ``ratio``: ``tick_frames`` less any
        that would touch the 0° mark. A frame at -0.02° landed one device pixel
        beside it, and the pair read as a stray line; the taller 0° mark stands
        for that frame, which the pointer still finds.
        """

        line = max(1, round(ratio))  # Device pixels, as paintEvent's lines.
        zeros = [round(self.x_at(mark.position) * ratio) for mark in self.axis.marks if mark.zero]
        return [index for index in self.tick_frames()
                if all(abs(round(self.frame_x(index) * ratio) - zero) >= 2 * line for zero in zeros)]

    def numbers(self) -> list[tuple[QRectF, str]]:
        """Each number that has room, with its place. An end number stays inside the ruler."""

        if self.narrow:
            return []
        metrics = QFontMetricsF(self.numbers_font)
        marks = self.axis.marks
        widths = [metrics.horizontalAdvance(mark.text) for mark in marks]
        edge = NUMBERS_INSET
        centres = [max(width / 2 + edge, min(self.x_at(mark.position), self.width() - width / 2 - edge))
                   for mark, width in zip(marks, widths)]
        return [(QRectF(centres[i] - widths[i] / 2, NUMBERS_TOP, widths[i] + 1, metrics.height()), marks[i].text)
                for i in numbers_that_fit(marks, centres, widths)]

    # ------------------------------------------------------------------ input

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt API
        if event.button() != Qt.MouseButton.LeftButton or not self.has_ticks():
            event.ignore()
            return
        event.accept()
        self.setSliderDown(True)
        self.follow_pointer(event.position().x())

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 - Qt API
        event.accept()
        if self.has_ticks():
            self.follow_pointer(event.position().x())

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt API
        if event.button() != Qt.MouseButton.LeftButton:
            event.ignore()
            return
        event.accept()
        self.setSliderDown(False)
        if not self.rect().contains(event.position().toPoint()):
            self.set_hover(None)

    def follow_pointer(self, x: float) -> None:
        index = self.frame_at(x)
        self.set_hover(index)
        if self.isSliderDown():
            self.setValue(index)

    def leaveEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().leaveEvent(event)
        if not self.isSliderDown():
            self.set_hover(None)

    def hideEvent(self, event) -> None:  # noqa: N802 - Qt API
        self.setSliderDown(False)
        self.set_hover(None)
        super().hideEvent(event)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().resizeEvent(event)
        self.set_hover(None)

    # ------------------------------------------------------------------ paint

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt API
        if not self.has_ticks():
            return
        painter = QPainter(self)
        ratio = self.devicePixelRatioF()
        line = max(1, round(ratio)) / ratio  # One line of whole device pixels.

        def upright(x: float, width: float, height: float, colour: str) -> None:
            left = round((x - width / 2) * ratio) / ratio
            painter.fillRect(QRectF(left, TRACK_Y - height / 2, width, height), QColor(colour))

        painter.fillRect(QRectF(self.track_left(), TRACK_Y - TRACK_HEIGHT / 2, self.track_width(), TRACK_HEIGHT),
                         QColor(CANVAS_CHROME.border_strong))
        for index in self.painted_ticks(ratio):
            upright(self.frame_x(index), line, TICK_HEIGHT, CANVAS_CHROME.text_muted)
        for mark in self.axis.marks:
            if mark.zero:
                upright(self.x_at(mark.position), line, ZERO_HEIGHT, CANVAS_CHROME.text_muted)
        painter.setFont(self.numbers_font)
        painter.setPen(QColor(CANVAS_CHROME.text_muted))
        for rect, text in self.numbers():
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
        self.paint_handle(painter)
        if self.hover is not None and self.hover != self.value():
            upright(self.frame_x(self.hover), 2.0, ZERO_HEIGHT, CANVAS_CHROME.text_strong)
        # Above the ring, so a one-frame step does not hide it.
        bar = self.view.bar
        if bar is not None and bar < len(self.axis.positions):
            upright(self.frame_x(bar), BAR_WIDTH, BAR_HEIGHT, CANVAS_CHROME.accent)
        if self.hasFocus():
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(CANVAS_CHROME.accent), 1))
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), RADIUS_CONTROL, RADIUS_CONTROL)
        painter.end()

    def paint_handle(self, painter: QPainter) -> None:
        """A disc on the frame on screen; a ring on a requested frame that is not."""

        border = 1.0 if self.view.settled else 2.0
        fill = CANVAS_CHROME.text_strong if self.view.settled else CANVAS_CHROME.background
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(CANVAS_CHROME.accent), border))
        painter.setBrush(QColor(fill))
        radius = (HANDLE_SIZE - border) / 2
        painter.drawEllipse(QPointF(self.frame_x(self.value()), TRACK_Y), radius, radius)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)


class FrameBand(QWidget):
    """Joined to the bottom of the image. It keeps its height, so the image does not move between rows.

    The ruler and the readout are placed by geometry: their places depend on
    the width, the readout and whether there is a ruler, and a layout would
    move the image's size each time one of them changed.
    """

    def __init__(self, ruler: FrameRuler, readout: QLabel, line: QLabel, stage: QWidget, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("viewerFrameBand")
        self.setProperty("canvasBand", True)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(BAND_HEIGHT_PX)
        self.ruler, self.readout, self.line, self.stage = ruler, readout, line, stage
        self.view = FrameView(FrameAxis(0))
        self.brief = ""
        self.details = ""
        for child in (ruler, readout, line):
            child.setParent(self)
        line.setWordWrap(False)
        line.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        line.hide()
        ruler.numbers_font = QFont(self.font())
        ruler.numbers_font.setPointSizeF(TYPE_CAPTION)
        ruler.hover_changed = self.place_tip
        self.tip = QLabel(stage)
        self.tip.setObjectName("frameTip")
        self.tip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.tip.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.tip.hide()

    def show_view(self, view: FrameView) -> None:
        self.view = view
        self.ruler.set_view(view)
        self.place()

    def set_message(self, brief: str, details: str, tone: str) -> None:
        """The exception to say under the readout: ``brief`` on the band, ``details`` in its tooltip."""

        self.brief, self.details = brief, details if brief else ""
        self.line.setToolTip(self.details)
        set_tone(self.line, tone)
        self.place()

    # ------------------------------------------------------------------ places

    def place(self) -> None:
        for label in (self.readout, self.line):
            label.ensurePolished()
        text = self.view.readout
        text_width = self.readout.fontMetrics().horizontalAdvance(text)
        self.readout.setWordWrap(False)
        if self.view.ruler:
            column = self.readout.fontMetrics().horizontalAdvance(self.view.axis.widest_readout) + 2
            length = self.width() - RULER_INSET_PX - RULER_GAP_PX - column - READOUT_INSET_PX
            if length >= MIN_RULER_PX:
                said = self.place_beside(column, length)
            else:
                said = self.place_under()
        elif text_width <= self.width() - 2 * READOUT_INSET_PX:
            said = self.place_alone()
        else:
            # Too narrow for one line: the parts of the text, centred on two.
            text = text.replace(" · ", "\n")
            self.readout.setWordWrap(True)
            self.readout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.readout.setGeometry(READOUT_INSET_PX, 1, self.width() - 2 * READOUT_INSET_PX, BAND_HEIGHT_PX - 1)
            said = self.say_line(0)
        self.readout.setText(text)
        # With no room for the line, the readout takes its colour and its tooltip.
        set_tone(self.readout, "warn" if self.brief and not said else "")
        self.describe(with_details=not said)

    def place_beside(self, column: int, length: int) -> bool:
        self.ruler.set_narrow(False)
        self.ruler.setGeometry(RULER_INSET_PX - TICK_INSET_PX, RULER_TOP_PX, length + 2 * TICK_INSET_PX, 45)
        self.readout.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.readout.setGeometry(self.width() - READOUT_INSET_PX - column, 1, column, 36)
        # The line may go as far as the ruler, whose last number ends inside it.
        return self.say_line(column + RULER_GAP_PX - TICK_INSET_PX)

    def place_under(self) -> bool:
        left = NARROW_RULER_INSET_PX - NARROW_TICK_INSET_PX
        self.ruler.set_narrow(True)
        self.ruler.setGeometry(left, RULER_TOP_PX, max(0, self.width() - 2 * left), 26)
        self.readout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.readout.setGeometry(0, 29, self.width(), 22)
        return self.say_line(0)

    def place_alone(self) -> bool:
        said = self.say_line(self.width() - 2 * READOUT_INSET_PX)
        self.readout.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.readout.setGeometry(READOUT_INSET_PX, 1, self.width() - 2 * READOUT_INSET_PX,
                                 33 if said and self.brief else BAND_HEIGHT_PX - 1)
        return said

    def say_line(self, room: int) -> bool:
        """Show as much of the exception as fits in ``room``: all of it, or its first part."""

        metrics = self.line.fontMetrics()
        choices = (self.brief, self.brief.split(" · ")[0])
        text = next((choice for choice in choices if choice and metrics.horizontalAdvance(choice) <= room), "")
        self.line.setText(text)
        self.line.setGeometry(self.width() - READOUT_INSET_PX - room, 31, max(0, room), 17)
        self.line.setVisible(bool(text))
        return bool(text) or not self.brief

    def describe(self, *, with_details: bool) -> None:
        sentence = self.view.description
        self.readout.setAccessibleDescription(sentence)
        # The details never hold the frame: the sentence is its one home (CC11).
        self.readout.setToolTip("\n".join((sentence, self.details)) if with_details and self.details else sentence)

    def place_tip(self) -> None:
        """The frame that a click selects, above the band and inside the image."""

        index = self.ruler.hover
        if index is None or not self.ruler.has_ticks():
            self.tip.hide()
            return
        self.tip.ensurePolished()
        text = self.view.axis.widest_readout
        width = min(self.tip.fontMetrics().horizontalAdvance(text) + 2 * TIP_PADDING_PX, self.stage.width() - 2 * TIP_EDGE_PX)
        self.tip.setFixedSize(width, TIP_HEIGHT_PX)
        self.tip.setText(self.view.axis.readout(index))
        x = round(self.ruler.x() + self.ruler.frame_x(index) - width / 2)
        x = max(TIP_EDGE_PX, min(x, self.stage.width() - TIP_EDGE_PX - width))
        self.tip.move(x, self.stage.height() - TIP_GAP_PX - TIP_HEIGHT_PX)
        self.tip.show()
        self.tip.raise_()

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().resizeEvent(event)
        self.place()

    def changeEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange) and hasattr(self, "tip"):
            self.place()


def set_tone(label: QLabel, tone: str) -> None:
    if (label.property("tone") or "") != tone:
        label.setProperty("tone", tone)
        label.style().unpolish(label)
        label.style().polish(label)

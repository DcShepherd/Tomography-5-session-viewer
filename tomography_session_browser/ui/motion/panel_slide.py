"""Panel slide components for the motion: a side panel sliding from its own
edge (``PanelSlide``), and a panel gliding between two places (``PanelGlide``)."""
from __future__ import annotations
from collections.abc import Callable
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QWidget
from tomography_session_browser.ui.motion.spring import Spring
from tomography_session_browser.ui.motion.tokens import (
    MOTION_CONTEXT_MOVE, MOTION_DOCK_OPEN, MOTION_DOCK_CLOSE, PIXEL_SETTLE_DISTANCE, PIXEL_SETTLE_VELOCITY, SpringSpec,
)


class SlideBackdrop(QWidget):
    """An opaque fill over a panel that is sliding in, until its picture lands."""

    def __init__(self, parent: QWidget, geometry: QRect, colour: QColor) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self._colour = QColor(colour)
        self.setGeometry(geometry)

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt API
        QPainter(self).fillRect(self.rect(), self._colour)


class PanelSlide(QWidget):
    """A side panel's snapshot sliding in from, or out to, its own edge.

    Plan F5.2. The panel itself is shown or hidden at once, so the window lays
    out a single time. This widget is the panel's picture, moved on a spring,
    and it removes itself when it settles. Animating the dock's real width
    re-laid out the whole window on every frame (40–125 ms a frame natively).

    It is opaque and *moved*, so each frame Qt repaints only the strip it
    uncovers; a transparent overlay repainted everything beneath it every
    frame. Mouse events pass straight through. Entering, the panel is already
    in place underneath, so an opaque ``backdrop`` in the panel's own colour
    covers it until the picture arrives; leaving, the widened workspace shows
    behind the picture as it goes.

    A toggle mid-way turns it round (``reverse``): the spring keeps its value
    and velocity, so the picture heads back from where it is instead of
    vanishing and starting over from the far edge.
    """

    def __init__(
        self,
        parent: QWidget,
        geometry: QRect,
        picture: QPixmap,
        *,
        from_left: bool,
        entering: bool,
        backdrop: QColor | None = None,
        spec: SpringSpec | None = None,
        on_finished: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("panelSlide")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self._home = QRect(geometry)
        self._picture = picture
        self._from_left = from_left
        self._entering = entering
        # Called when an entering slide arrives, before its picture goes
        # (never on ``dismiss``): the real panel can take the picture's place.
        self._on_finished = on_finished
        self.backdrop = (
            SlideBackdrop(parent, geometry, backdrop) if entering and backdrop is not None else None
        )
        width = max(1, geometry.width())
        # How far out the picture is: 0 at the panel's place, 1 past its edge.
        self._spec = spec
        self._out = Spring(
            1.0 if entering else 0.0,
            spec=spec or (MOTION_DOCK_OPEN if entering else MOTION_DOCK_CLOSE),
            on_update=self._moved,
            on_settled=self._arrived,
            widget=self,
            # Within half a pixel of home, and all but still.
            settle_distance=PIXEL_SETTLE_DISTANCE / width,
            settle_velocity=PIXEL_SETTLE_VELOCITY / width,
        )

        # The shared ticker must never step a slide destroyed mid-way (the
        # window closing, or a second toggle replacing it). The handler holds
        # the spring and the backdrops, not this widget.
        backdrops = [self.backdrop] if self.backdrop is not None else []
        self._backdrops = backdrops

        def _cleanup(*_args, spring=self._out, backdrops=backdrops) -> None:
            if spring.is_animating:
                spring.reset(spring.value)
            for backdrop in backdrops:
                try:
                    backdrop.deleteLater()
                except RuntimeError:
                    pass  # went with its parent

        self.destroyed.connect(_cleanup)
        self.resize(geometry.size())
        self._moved(self._out.value)
        if self.backdrop is not None:
            self.backdrop.show()
            self.backdrop.raise_()
        self.show()
        self.raise_()
        self._out.set_target(0.0 if entering else 1.0)

    def dismiss(self) -> None:
        """Remove the slide now, finished or not."""

        self._out.reset(self._out.value)
        self._finish()

    def reverse(self, *, backdrop: QColor | None = None, on_finished: Callable[[], None] | None = None) -> None:
        """Head back the other way from where the picture is now.

        Turning to enter, the real panel is back in place underneath, so a
        ``backdrop`` covers it until the picture arrives, and ``on_finished``
        runs then. Turning to leave, any backdrop goes: the widened page
        shows behind the picture.
        """

        self._entering = not self._entering
        if self._entering:
            self._on_finished = on_finished
            if self.backdrop is None and backdrop is not None:
                self.backdrop = SlideBackdrop(self.parentWidget(), self._home, backdrop)
                self._backdrops.append(self.backdrop)
            if self.backdrop is not None:
                self.backdrop.show()
                self.backdrop.raise_()
            self.raise_()
        else:
            self._on_finished = None
            if self.backdrop is not None:
                self.backdrop.hide()
        self._out.spec = self._spec or (MOTION_DOCK_OPEN if self._entering else MOTION_DOCK_CLOSE)
        self._out.set_target(0.0 if self._entering else 1.0)

    @property
    def entering(self) -> bool:
        return self._entering

    @property
    def progress(self) -> float:
        """How far along the current direction it has travelled, 0 to 1."""

        out = min(1.0, max(0.0, self._out.value))
        return 1.0 - out if self._entering else out

    def picture_offset(self) -> int:
        """How far the picture sits from the panel's place, towards its edge."""

        out = min(1.0, max(0.0, self._out.value))
        distance = round(out * self._home.width())
        return -distance if self._from_left else distance

    def _moved(self, _value: float) -> None:
        self.move(self._home.x() + self.picture_offset(), self._home.y())

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt API
        QPainter(self).drawPixmap(0, 0, self._picture)

    def _arrived(self) -> None:
        on_finished, self._on_finished = self._on_finished, None
        if on_finished is not None and self._entering:
            on_finished()
        self._finish()

    def _finish(self) -> None:
        if self.backdrop is not None:
            self.backdrop.hide()
        self.hide()
        self.deleteLater()


def _lerp_rect(start: QRect, end: QRect, t: float) -> QRect:
    def mix(a: int, b: int) -> int:
        return round(a + (b - a) * t)

    return QRect(mix(start.left(), end.left()), mix(start.top(), end.top()),
                 max(0, mix(start.width(), end.width())), max(0, mix(start.height(), end.height())))


def _travel(start: QRect, end: QRect) -> float:
    return max(1.0, float(max(abs(end.top() - start.top()), abs(end.left() - start.left()),
                              abs(end.bottom() - start.bottom()), abs(end.right() - start.right()))))


class PanelGlide(QWidget):
    """``PanelSlide`` between two rectangles: the stacked Context's move (D9 V4.2).

    The panel is already in its final place, laid out once; an opaque
    ``backdrop`` covers that place until the picture lands. The picture, of
    the panel as it now stands, is drawn in a frame that moves from ``start``
    to ``end`` on a critically damped spring (``MOTION_CONTEXT_MOVE``) and is
    clipped to it, its top-left kept at the frame's top-left. The frame never
    rises above ``min_top`` (the list's last row), so it never covers the
    rows. Its one-pixel divider turns from the top edge to the left edge with
    the spring's progress, or back (board 7).

    ``retarget`` continues from the painted rectangle and speed. Mouse events
    pass through; it removes itself when it settles or is dismissed.
    """

    def __init__(
        self,
        parent: QWidget,
        start: QRect,
        end: QRect,
        picture: QPixmap,
        *,
        backdrop: QColor,
        line: QColor,
        top_line_at_end: bool,
        min_top: int | None = None,
        spec: SpringSpec | None = None,
        on_finished: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("panelGlide")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self._spec = spec or MOTION_CONTEXT_MOVE
        self._colour, self._line = QColor(backdrop), QColor(line)
        self._on_finished = on_finished
        self._min_top = min_top
        self._spring: Spring | None = None
        self.backdrop = SlideBackdrop(parent, end, backdrop)
        springs: list[Spring] = []
        self._springs = springs

        # The shared ticker must never step a glide destroyed mid-way.
        def _cleanup(*_args, backdrop=self.backdrop, springs=springs) -> None:
            for spring in springs:
                if spring.is_animating:
                    spring.reset(spring.value)
            try:
                backdrop.deleteLater()
            except RuntimeError:
                pass  # went with its parent

        self.destroyed.connect(_cleanup)
        self.backdrop.show()
        self.backdrop.raise_()
        self.show()
        self.raise_()
        self._aim(start, end, picture, top_line_at_end=top_line_at_end, velocity=0.0)

    def _aim(self, start: QRect, end: QRect, picture: QPixmap, *, top_line_at_end: bool, velocity: float) -> None:
        self._start, self._end = QRect(start), QRect(end)
        self._picture = picture
        self._top_line_at_end = top_line_at_end
        travel = _travel(start, end)
        if self._spring is not None:
            self._spring.reset(self._spring.value)
        spring = Spring(0.0, spec=self._spec, on_update=self._moved, on_settled=self._arrived, widget=self,
                        settle_distance=PIXEL_SETTLE_DISTANCE / travel, settle_velocity=PIXEL_SETTLE_VELOCITY / travel)
        spring.velocity = velocity
        self._spring = spring
        self._springs.append(spring)
        self._moved(0.0)
        spring.set_target(1.0)

    def retarget(self, end: QRect, picture: QPixmap, *, top_line_at_end: bool, min_top: int | None) -> None:
        """Head for a new place from the painted rectangle, keeping the speed.

        The speed in pixels carries over; heading back, it first slows the
        frame, so the reversal has no jump.
        """

        here = self.painted_rect()
        spring = self._spring
        old_travel = _travel(self._start, self._end)
        new_travel = _travel(here, end)
        velocity = 0.0 if spring is None else -abs(spring.velocity) * old_travel / new_travel
        self._min_top = min_top
        self.backdrop.setGeometry(end)
        self.backdrop.show()
        self.backdrop.raise_()
        self.raise_()
        self._aim(here, end, picture, top_line_at_end=top_line_at_end, velocity=velocity)

    def follow(self, end: QRect, *, min_top: int | None) -> None:
        """The same place moved with the layout: end there, keeping the progress."""

        self._end, self._min_top = QRect(end), min_top
        self.backdrop.setGeometry(end)
        self._moved(self.progress)

    @property
    def progress(self) -> float:
        return 0.0 if self._spring is None else min(1.0, max(0.0, self._spring.value))

    @property
    def end(self) -> QRect:
        return QRect(self._end)

    def painted_rect(self) -> QRect:
        rect = _lerp_rect(self._start, self._end, self.progress)
        if self._min_top is not None and rect.top() < self._min_top:
            rect.setTop(self._min_top)
        return rect

    def dismiss(self) -> None:
        if self._spring is not None:
            self._spring.reset(self._spring.value)
        self._finish()

    def _moved(self, _value: float) -> None:
        self.setGeometry(self.painted_rect())
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt API
        painter = QPainter(self)
        painter.fillRect(self.rect(), self._colour)
        painter.drawPixmap(0, 0, self._picture)
        top = self.progress if self._top_line_at_end else 1.0 - self.progress
        for opacity, horizontal in ((top, True), (1.0 - top, False)):
            if opacity <= 0.0:
                continue
            colour = QColor(self._line)
            colour.setAlphaF(colour.alphaF() * opacity)
            if horizontal:
                painter.fillRect(0, 0, self.width(), 1, colour)
            else:
                painter.fillRect(0, 0, 1, self.height(), colour)

    def _arrived(self) -> None:
        on_finished, self._on_finished = self._on_finished, None
        if on_finished is not None:
            on_finished()
        self._finish()

    def _finish(self) -> None:
        self.backdrop.hide()
        self.hide()
        self.deleteLater()

"""The keyboard focus ring: one sign of focus for the whole app (polish plan batch 3).

Q-DL-6 candidate 2 (1 December 2026): a ring ``FOCUS_RING_WIDTH`` wide,
``FOCUS_RING_GAP`` outside the control, in the palette's ``focus_ring``
colour, on keyboard focus only. Style sheets cannot draw an outline with an
offset, so it is painted: one small overlay per window follows the focused
widget (``FocusRingOverlay``). The style sheets no longer recolour anything on
``:focus``; a guard test keeps it that way.

Keyboard or mouse: Qt sets the window's ``WA_KeyboardFocusChange`` on Tab,
Shift+Tab and a shortcut, before ``QApplication.focusChanged`` fires, and
clears it when a click moves focus. A click on the widget that already has
focus leaves it set, so the controller watches that one widget for a press.
It never filters the whole application (an app-wide filter costs about 15 %):
it listens to ``focusChanged`` and, while a widget has focus, to that widget
and its ancestors for moves, resizes and presses.

Item views draw the ring on their current row instead (``paintsOwnFocusRing``):
the project tree, the viewer lists and the Tomograms list in the row's 2 px
card margin. Their delegates ask ``keyboard_focus_shown``. A scroll area
without row rings (the canvas, a table, a text box) gets the ring just inside
its own edge, since a ring outside would cover its neighbours.
"""
from __future__ import annotations

import shiboken6
from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QKeyEvent, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QAbstractScrollArea,
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QTabBar,
    QWidget,
)

from tomography_session_browser.presentation.design_tokens import (
    CANVAS_CHROME,
    FOCUS_RING_GAP,
    FOCUS_RING_WIDTH,
    RADIUS_CARD,
    RADIUS_CONTROL,
)
from tomography_session_browser.ui.theme import current_palette

#: A widget property: the widget paints its own keyboard ring (item rows, the switch).
OWN_RING_PROPERTY = "paintsOwnFocusRing"
#: A widget property: the corner radius of the control, when not ``RADIUS_CONTROL``.
RING_RADIUS_PROPERTY = "focusRingRadius"
#: Object names of the canvas stages: chrome there keeps the dark palette in both themes.
CANVAS_STAGES = frozenset({"viewerStage", "tomogramStage"})
OVERLAY_NAME = "focusRingOverlay"

_WATCHED_EVENTS = frozenset({
    QEvent.Type.Move, QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.Hide,
    QEvent.Type.ParentChange, QEvent.Type.EnabledChange,
})
_ARROWS = frozenset({Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down})

_controller: FocusRingController | None = None


def is_arrow_press(event: QEvent) -> bool:
    """An arrow key press: navigation that shows the ring again after a click.

    The controller only watches keys; it consumes none, so it has no local keys
    for the shortcut Help (``ui.local_keys``).
    """

    return isinstance(event, QKeyEvent) and event.type() == QEvent.Type.KeyPress and event.key() in _ARROWS


def keyboard_focus_shown(widget: QWidget | None) -> bool:
    """Whether ``widget`` has focus that the keyboard gave, not taken since by a click."""

    if widget is None or not widget.hasFocus():
        return False
    window = widget.window()
    if window is None or not window.testAttribute(Qt.WidgetAttribute.WA_KeyboardFocusChange):
        return False
    return _controller is None or not (_controller.clicked and _controller.target is widget)


def ring_colour(widget: QWidget) -> QColor:
    """The palette's ring colour; canvas chrome keeps the dark palette's."""

    current = widget
    while current is not None:
        if current.objectName() in CANVAS_STAGES:
            return QColor(CANVAS_CHROME.focus_ring)
        current = current.parentWidget()
    return QColor(current_palette().focus_ring)


def ring_path(control: QRectF, radius: float, *, inside: bool = False) -> QPainterPath:
    """The ring for a control at ``control`` with corners of ``radius``.

    Outside: ``FOCUS_RING_GAP`` clear of the control, ``FOCUS_RING_WIDTH``
    wide, its corners concentric with the control's. Inside: on the
    control's edge, inward.
    """

    width, gap = float(FOCUS_RING_WIDTH), float(FOCUS_RING_GAP)
    if inside:
        outer, outer_radius = control, radius
    else:
        outer = control.adjusted(-gap - width, -gap - width, gap + width, gap + width)
        outer_radius = radius + gap + width
    inner = outer.adjusted(width, width, -width, -width)
    path = QPainterPath()
    path.setFillRule(Qt.FillRule.OddEvenFill)
    path.addRoundedRect(outer, outer_radius, outer_radius)
    path.addRoundedRect(inner, max(outer_radius - width, 0.0), max(outer_radius - width, 0.0))
    return path


def ring_target(widget: QWidget) -> QWidget:
    """The control the ring goes round: a spin box or combo box for its line edit,
    or what the widget names as its ``focus_ring_target``."""

    named = getattr(widget, "focus_ring_target", None)
    if callable(named):
        named = named()
    if isinstance(named, QWidget):
        return named
    parent = widget.parentWidget()
    if isinstance(parent, (QAbstractSpinBox, QComboBox)):
        return parent
    return widget


def _radius(target: QWidget, inside: bool) -> float:
    value = target.property(RING_RADIUS_PROPERTY)
    radius = float(value) if isinstance(value, (int, float)) else float(RADIUS_CARD if inside else RADIUS_CONTROL)
    return min(radius, target.width() / 2, target.height() / 2)


class FocusRingOverlay(QWidget):
    """Paints the ring for one window. Mouse-transparent; sized to the ring."""

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self.setObjectName(OVERLAY_NAME)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.path = QPainterPath()
        self.colour = QColor()
        self.clip: QRect | None = None
        self.hide()

    def show_ring(self, path: QPainterPath, colour: QColor, clip: QRect | None) -> None:
        """Show ``path`` (window coordinates), clipped to ``clip`` (window coordinates) if given."""

        bounds = path.boundingRect().toAlignedRect().adjusted(-1, -1, 1, 1)
        if clip is not None:
            bounds = bounds.intersected(clip)
        if bounds.isEmpty():
            self.hide()
            return
        self.path = path.translated(-bounds.left(), -bounds.top())
        self.colour = colour
        self.clip = clip.translated(-bounds.left(), -bounds.top()) if clip is not None else None
        self.setGeometry(bounds)
        self.raise_()
        self.show()
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt API
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.clip is not None:
            painter.setClipRect(self.clip)
        painter.fillPath(self.path, self.colour)
        painter.end()


def overlay_for(window: QWidget) -> FocusRingOverlay:
    found = window.findChild(FocusRingOverlay, OVERLAY_NAME, Qt.FindChildOption.FindDirectChildrenOnly)
    return found if found is not None else FocusRingOverlay(window)


class FocusRingController(QObject):
    """Follows ``QApplication.focusChanged`` and places the ring (see the module docstring)."""

    def __init__(self, app: QApplication) -> None:
        super().__init__(app)
        self.target: QWidget | None = None
        #: A click on the focused widget hid its ring; arrow keys show it again.
        self.clicked = False
        self.watched: list[QWidget] = []
        #: Focus moved since the last placement (``place``), and from where.
        self.moved = False
        self.previous: QWidget | None = None
        self.scheduled = False
        app.focusChanged.connect(self.focus_changed)

    # -- following focus ----------------------------------------------------------
    # Work waits for the next pass of the event loop (``schedule``): focus also
    # moves while a window is being destroyed, and a child added to it or a
    # filter put on it then would touch a dying widget. The pass checks every
    # widget is still alive.

    def focus_changed(self, _old: QWidget | None, new: QWidget | None) -> None:
        # Touches no widget: this also runs inside a window's destructor.
        self.clicked = False
        if self.previous is None:
            self.previous = self.target
        self.target = new
        self.moved = True
        self.schedule()

    def schedule(self) -> None:
        if not self.scheduled:
            self.scheduled = True
            QTimer.singleShot(0, self.place)

    def place(self) -> None:
        self.scheduled = False
        if self.moved:
            self.moved = False
            previous, self.previous = self.previous, None
            if previous is not None and previous is not self.target and shiboken6.isValid(previous):
                self.repaint_own_ring(previous)
            self.unwatch()
            if self.target is not None and not shiboken6.isValid(self.target):
                self.target = None
            for overlay in self.overlays():
                overlay.hide()
            self.watch(self.target)
        self.refresh()

    def overlays(self) -> list[FocusRingOverlay]:
        found = []
        for window in QApplication.topLevelWidgets():
            if shiboken6.isValid(window):
                child = window.findChild(FocusRingOverlay, OVERLAY_NAME, Qt.FindChildOption.FindDirectChildrenOnly)
                if child is not None and child.isVisible():
                    found.append(child)
        return found

    def watch(self, new: QWidget | None) -> None:
        if new is not None:
            chain: list[QWidget] = []
            current: QWidget | None = new
            while current is not None:
                chain.append(current)
                if current.isWindow():
                    break
                current = current.parentWidget()
            target = ring_target(new)
            if target is not new and target not in chain:
                chain.append(target)
            if isinstance(new, QAbstractScrollArea):
                chain.append(new.viewport())  # A click on a view arrives at its viewport.
            for widget in chain:
                widget.installEventFilter(self)
            self.watched = chain

    def unwatch(self) -> None:
        for widget in self.watched:
            if shiboken6.isValid(widget):
                widget.removeEventFilter(self)
        self.watched = []

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 - Qt API
        # Only presses and keys (live input) look at widgets; the rest may come
        # from a widget being destroyed, so they only schedule a placement.
        kind = event.type()
        target = self.target
        if target is None:
            return False
        if kind in _WATCHED_EVENTS:
            self.schedule()
            return False
        if kind == QEvent.Type.MouseButtonPress and self.pressed_on(watched):
            if not self.clicked:
                self.clicked = True
                self.repaint_own_ring(target)
                self.schedule()
        elif watched is target and is_arrow_press(event):
            if self.clicked:
                self.clicked = False
                self.repaint_own_ring(target)
                self.schedule()
        elif kind == QEvent.Type.KeyRelease and watched is target:
            self.schedule()  # A tab bar's current tab may have moved.
        return False

    def pressed_on(self, watched) -> bool:
        target = self.target
        if target is None or not shiboken6.isValid(target):
            return False
        if watched is target or watched is ring_target(target):
            return True
        return isinstance(target, QAbstractScrollArea) and watched is target.viewport()

    # -- placing the ring ---------------------------------------------------------

    def refresh(self) -> None:
        target = self.target
        if target is None:
            return
        if not shiboken6.isValid(target):
            self.target = None
            self.watched = []
            return
        if target.property(OWN_RING_PROPERTY):
            self.repaint_own_ring(target)
            self.hide_overlay(target)
            return
        window = target.window()
        if (window is None or not window.isVisible() or not keyboard_focus_shown(target) or not target.isVisible()
                or window.windowType() == Qt.WindowType.ToolTip):
            self.hide_overlay(target)
            return
        control = ring_target(target)
        # A row in a popup menu spans the menu's width, so its ring goes inside, as a list row's does.
        inside = isinstance(control, QAbstractScrollArea) or window.windowType() == Qt.WindowType.Popup
        if isinstance(target, QTabBar) and target.currentIndex() >= 0:
            local = QRectF(target.tabRect(target.currentIndex()))
            origin = target.mapTo(window, QPoint(0, 0))
            radius = float(RADIUS_CONTROL)
        else:
            local = QRectF(control.rect())
            origin = control.mapTo(window, QPoint(0, 0))
            radius = _radius(control, inside)
        rect = local.translated(origin.x(), origin.y())
        overlay = overlay_for(window)
        overlay.show_ring(ring_path(rect, radius, inside=inside), ring_colour(control), self.clip_for(control, window))

    @staticmethod
    def clip_for(control: QWidget, window: QWidget) -> QRect | None:
        """The viewport of the nearest scroll area holding ``control``, in window coordinates."""

        current = control.parentWidget()
        while current is not None and current is not window:
            parent = current.parentWidget()
            if isinstance(parent, QAbstractScrollArea) and parent.viewport() is current:
                return QRect(current.mapTo(window, QPoint(0, 0)), current.size())
            current = parent
        return None

    @staticmethod
    def hide_overlay(widget: QWidget) -> None:
        if not shiboken6.isValid(widget):
            return
        window = widget.window()
        if window is None:
            return
        found = window.findChild(FocusRingOverlay, OVERLAY_NAME, Qt.FindChildOption.FindDirectChildrenOnly)
        if found is not None:
            found.hide()

    @staticmethod
    def repaint_own_ring(widget: QWidget) -> None:
        if not shiboken6.isValid(widget) or not widget.property(OWN_RING_PROPERTY):
            return
        (widget.viewport() if isinstance(widget, QAbstractScrollArea) else widget).update()


def install_focus_ring(app: QApplication) -> FocusRingController:
    """Start the ring for ``app`` (once; later calls return the same controller)."""

    global _controller  # noqa: PLW0603 - one per process, like the app
    try:
        current = _controller is not None and _controller.parent() is app
    except RuntimeError:  # the controller went with an earlier application
        current = False
    if not current:
        _controller = FocusRingController(app)
    return _controller


def uninstall_focus_ring() -> None:
    """Stop the ring (tests that start it end with this)."""

    global _controller  # noqa: PLW0603
    controller, _controller = _controller, None
    if controller is None or not shiboken6.isValid(controller):
        return
    app = QApplication.instance()
    if app is not None:
        app.focusChanged.disconnect(controller.focus_changed)
    controller.unwatch()
    for overlay in controller.overlays():
        overlay.hide()
    controller.target = None
    controller.deleteLater()

"""Where the Context panel stands: its own column, stacked under a short list,
or the drawer (D9 V4, boards 3 B and 5–8).

Each placement is a layout state of the same panel, never a setting. One pure
function decides it (``decide_placement``), the drawer from the window's width
as well; ``GLIDES`` names the two changes that may glide; one policy says
whether such a change glides or moves at once (``GlidePolicy``, rule M2); and
``ContextPlacement.reconcile`` applies the decision from live state, so a stale
decision can never apply. ``ContextPlacement`` is the one writer of the
placement; ``ShellChrome`` reads it and does the drawer's widget work.

Hidden is not a placement: it stays the saved preference
(``settings.context_panel_visible``), and no placement change shows a hidden
Context again.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import Enum
import time
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QWidget
import shiboken6

from tomography_session_browser.presentation.tab_keys import TabKey
from tomography_session_browser.ui.fit_first import clamped_share
from tomography_session_browser.ui.motion import PanelGlide, motion_enabled
from tomography_session_browser.ui.motion.tokens import CONTEXT_MOVE_QUIET_MS
from tomography_session_browser.ui.theme import current_palette
from tomography_session_browser.ui.widgets.panel_drawer import context_panel_as_drawer

if TYPE_CHECKING:
    from tomography_session_browser.ui.shell.chrome import ShellChrome
    from tomography_session_browser.ui.shell.work_area import WorkArea
    from tomography_session_browser.ui.viewer.viewer_tab import ViewerTab


class Placement(Enum):
    DOCK = "dock"
    STACKED = "stacked"
    DRAWER = "drawer"


#: The viewer tabs whose list column can hold Context (Atlas to Tilt series).
#: Summary and Tomograms keep their layouts.
STACKABLE_TABS = frozenset({
    TabKey.ATLAS, TabKey.OVERVIEW, TabKey.SEARCH_MAP, TabKey.SEARCH, TabKey.BATCH_POSITION, TabKey.TILT_SERIES,
})
#: A list is short when everything in its column fits in this share of the
#: column's height.
SHORT_LIST_SHARE = 0.5
#: How long the window must stay one size before the placement is decided again.
RESIZE_END_MS = 150
#: Context keeps the metadata's 300 px floor.
CONTEXT_DOCK_MIN_WIDTH_PX = 300
#: The Context width as a share of the window: the floor, the share, the ceiling.
CONTEXT_DOCK_WIDTH = (CONTEXT_DOCK_MIN_WIDTH_PX, 0.19, 460)


@dataclass(frozen=True, slots=True)
class PlacementInputs:
    window_width: int
    project_width: int
    """The Project dock's width as the drawer rule counts it (0 when it is hidden or floating)."""
    context_width: int
    """The Context dock's width as the drawer rule counts it."""
    was_drawer: bool
    """The drawer rule's hysteresis: the current placement is the drawer, or Focus restores one."""
    project_drawer: bool
    """The Project panel is a drawer: Context is one too."""
    focus_drawer: bool | None
    """In Focus the width does not decide: Image settings keep the dock (False),
    else each mode stays as it is. ``None`` outside Focus."""
    context_shown: bool
    """The docked preference shows Context, outside Focus."""
    stackable_tab: bool
    list_shown: bool
    """The list column is on screen: not collapsed to its selector, not empty."""
    list_short: bool
    image_settings: bool
    """Image settings are mounted in the side column (Tomograms)."""
    focus: bool


def context_drawer_wanted(inputs: PlacementInputs) -> bool:
    """Whether Context is the drawer: the page's width as if Context were docked (``context_panel_as_drawer``)."""

    if inputs.focus_drawer is not None:
        return inputs.focus_drawer
    return inputs.project_drawer or context_panel_as_drawer(
        inputs.window_width, inputs.project_width, inputs.context_width, currently_drawer=inputs.was_drawer)


def decide_placement(inputs: PlacementInputs) -> Placement:
    """The placement the inputs call for. Pure, for the tests."""

    if context_drawer_wanted(inputs):
        return Placement.DRAWER
    if (inputs.context_shown and inputs.stackable_tab and inputs.list_shown and inputs.list_short
            and not inputs.image_settings and not inputs.focus):
        return Placement.STACKED
    return Placement.DOCK


def list_is_short(needed_px: int, column_px: int) -> bool:
    return column_px > 0 and needed_px <= column_px * SHORT_LIST_SHARE


class Motion(Enum):
    GLIDE = "glide"
    AT_ONCE = "at once"


#: The changes that may glide; only they ask ``GlidePolicy``. Every other
#: change (to or from the drawer) moves at once; another short-list tab keeps the holder.
GLIDES = frozenset({(Placement.DOCK, Placement.STACKED), (Placement.STACKED, Placement.DOCK)})


class ContextWidth:
    """The one Context width, the same docked, stacked and in the full-height drawer.

    ``user`` is the width the user set by a drag (of the dock, or of the list
    column while stacked), for the window's lifetime; until then the fitted
    share of the window applies. Never saved.
    """

    def __init__(self, window: QWidget) -> None:
        self.window = window
        self.user: int | None = None

    def fitted(self) -> int:
        return clamped_share(*CONTEXT_DOCK_WIDTH, self.window.width())

    def width(self) -> int:
        return self.user if self.user else self.fitted()


class GlidePolicy:
    """Rule M2: a change glides, unless a move ended less than the quiet time
    ago; then it moves at once, with the page. A change during a glide
    continues it. Reduced motion is always at once. The clock is injected so
    tests do not wait.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic, *, quiet_ms: float = CONTEXT_MOVE_QUIET_MS) -> None:
        self._clock = clock
        self.quiet_s = quiet_ms / 1000.0
        self._last_move = float("-inf")

    def choose(self, *, gliding: bool, motion_allowed: bool) -> Motion:
        now = self._clock()
        if not motion_allowed:
            self._last_move = now
            return Motion.AT_ONCE
        if gliding:
            return Motion.GLIDE
        if now - self._last_move < self.quiet_s:
            self._last_move = now
            return Motion.AT_ONCE
        return Motion.GLIDE

    def note_settled(self) -> None:
        """A glide came to rest: the quiet time starts now."""

        self._last_move = self._clock()


class ContextPlacement(QObject):
    """Where Context stands: the one writer of ``placement``.

    Under a short list the panel moves into the work area's passive holder, a
    plain member of the list column's layout under the slots, so the holder and
    the list cannot disagree. The list column takes the Context width
    through ``WorkArea.apply``; the one list width comes back when the stack
    ends (list column D1, Q6).
    """

    def __init__(self, chrome: ShellChrome, work: WorkArea, *,
                 viewer_tabs: Callable[[], Mapping[TabKey, ViewerTab]],
                 current_key: Callable[[], TabKey | None],
                 clock: Callable[[], float] = time.monotonic) -> None:
        super().__init__(chrome.window)
        self.chrome = chrome
        self.holder = work.context_holder
        self.work = work
        self.viewer_tabs = viewer_tabs
        self.current_key = current_key
        self.policy = GlidePolicy(clock)
        #: Where Context stands now; only this owner writes it.
        self.placement = Placement.DOCK
        self.stacked_key: TabKey | None = None
        #: The one Context width (CB3).
        self.context_width = ContextWidth(chrome.window)
        self.glide: PanelGlide | None = None
        self.attached: set[TabKey] = set()
        self._pending = False
        work.resized.connect(self.fit_holder)
        self.resize_end = QTimer(self)
        self.resize_end.setSingleShot(True)
        self.resize_end.setInterval(RESIZE_END_MS)
        self.resize_end.timeout.connect(self.reconcile)
        for key, tab in viewer_tabs().items():
            self.attach(key, tab)

    # -- triggers ---------------------------------------------------------------

    def attach(self, key: TabKey, tab: ViewerTab) -> None:
        """Listen to a viewer tab: its rows replaced, and (while current) its list
        wanted or not (a collapse). Drags reach ``column_dragged``."""

        if key in self.attached or key not in STACKABLE_TABS:
            return
        self.attached.add(key)
        tab.rows_replaced.connect(self.request_reconcile)
        tab.list_wanted_changed.connect(lambda key=key: key == self.current_key() and self.request_reconcile())

    def request_reconcile(self) -> None:
        """Once, on the next turn: a tab change and its rows arrive together."""

        if self._pending:
            return
        self._pending = True
        QTimer.singleShot(0, self, self._run_pending)

    def _run_pending(self) -> None:
        self._pending = False
        self.reconcile()

    def window_resized(self) -> None:
        self.resize_end.start()

    # -- the decision -----------------------------------------------------------

    def inputs(self, was_drawer: bool | None = None) -> PlacementInputs:
        """The live state; ``was_drawer`` is the drawer mode Focus restores, if any."""

        chrome = self.chrome
        drawer = self.placement is Placement.DRAWER
        focus_drawer = None
        if chrome.transient_focus:
            focus_drawer = drawer if chrome.image_panel is None else False
        # The drawer's button says whether the drawer is open: the docked
        # preference is the saved one.
        shown = chrome.settings.context_panel_visible if drawer else chrome.actions.context.isChecked()
        key = self.current_key()
        tab = self.viewer_tabs().get(key) if key in STACKABLE_TABS else None
        pane = tab.parts.list_pane if tab is not None else None
        list_shown = pane is not None and pane.list_shown()
        short = False
        if list_shown:
            # The column runs the work area's height, shown or not yet shown.
            short = list_is_short(pane.stacked_list_height(), self.work.height())
        return PlacementInputs(
            window_width=chrome.window.width(),
            project_width=chrome.project_width_for_drawer_rule(),
            context_width=self.context_width.fitted(),
            was_drawer=drawer if was_drawer is None else was_drawer,
            project_drawer=chrome.project_drawer_mode,
            focus_drawer=focus_drawer,
            context_shown=shown and not chrome.transient_focus,
            stackable_tab=tab is not None,
            list_shown=list_shown,
            list_short=short,
            image_settings=chrome.image_panel is not None,
            focus=chrome.transient_focus,
        )

    def would_stack(self) -> bool:
        return decide_placement(self.inputs()) is Placement.STACKED

    def switch_moves_context(self) -> bool:
        """Whether a reconcile now would move Context between its dock and the
        list column (a change in ``GLIDES``). Read-only: it asks no ``GlidePolicy``.

        A tab switch that moves Context describes the new item first, so the
        glide's picture is of the new item (J1).
        """

        if not self.chrome.window.isVisible():
            return False
        return (self.placement, decide_placement(self.inputs())) in GLIDES

    def reconcile(self, switch: Callable[[], None] | None = None, *, at_once: bool = False) -> None:
        """Apply the placement the live state calls for, then the column's width.

        ``switch`` (a tab change) shows the incoming slot after Context leaves
        the old one and before it stacks in the new one (plan 5.4 step 4), so
        the column's width is written once. ``at_once``: no glide (Context
        hidden, Image settings coming in).
        """

        self._reconcile(switch, at_once=at_once)
        if self.placement is not Placement.STACKED:
            self.work.apply(None)

    def reconcile_drawer(self, *, was_drawer: bool | None = None) -> None:
        """At a resize: apply a change to or from the drawer now; the rest waits for the resize end.

        ``was_drawer`` is the drawer mode Focus restores, if any.
        """

        chrome = self.chrome
        current = self.placement
        target = decide_placement(self.inputs(was_drawer))
        if (target is Placement.DRAWER) == (current is Placement.DRAWER):
            if current is Placement.DRAWER:
                chrome.place_context_drawer()
            return
        if target is Placement.DRAWER:
            self.enter_drawer()
        else:
            self.leave_drawer(target)

    def enter_drawer(self) -> None:
        self.motion_for(self.placement, Placement.DRAWER, at_once=True)
        if self.placement is Placement.STACKED:
            self.unstack(Motion.AT_ONCE, dock_visible=False)
            self.work.apply(None)
        self.placement = Placement.DRAWER
        self.chrome.hold_context_in_drawer()

    def leave_drawer(self, target: Placement, switch: Callable[[], None] | None = None) -> None:
        """From the drawer straight to ``target`` (its dock, or stacked), at once."""

        self.motion_for(Placement.DRAWER, target, at_once=True)
        self.placement = Placement.DOCK
        self.chrome.give_context_back_from_drawer(show_dock=target is Placement.DOCK)
        if switch is not None:
            switch()
        key = self.current_key()
        if target is Placement.STACKED and key is not None:
            self.stack(key, Motion.AT_ONCE)
        else:
            self.work.apply(None)

    def _reconcile(self, switch: Callable[[], None] | None, *, at_once: bool) -> None:
        chrome = self.chrome
        if not chrome.window.isVisible():
            if switch is not None:
                switch()
            return
        current = self.placement
        target = decide_placement(self.inputs())
        if current is Placement.DRAWER and target is not Placement.DRAWER:
            self.leave_drawer(target, switch)
            return
        if target is Placement.DRAWER:
            if current is not Placement.DRAWER:
                self.enter_drawer()
            if switch is not None:
                switch()
            return
        key = self.current_key()
        if target is Placement.STACKED and current is Placement.STACKED and key is not None:
            # The same tab, or another short list (change 1): the holder stays.
            self.restack(key, switch)
            return
        if target is current and target is not Placement.STACKED:
            if switch is not None:
                switch()
            return
        motion = self.motion_for(current, target, at_once=at_once)
        if current is Placement.STACKED:
            self.unstack(motion, dock_visible=target is Placement.DOCK and chrome.actions.context.isChecked())
        if switch is not None:
            switch()
        if target is Placement.STACKED and key is not None:
            self.stack(key, motion)

    def motion_for(self, previous: Placement, target: Placement, *, at_once: bool = False) -> Motion:
        if at_once or (previous, target) not in GLIDES:
            self.policy.choose(gliding=False, motion_allowed=False)
            return Motion.AT_ONCE
        chrome = self.chrome
        allowed = motion_enabled(chrome.window) and not chrome.loading_active()
        if previous is Placement.DOCK and not chrome.context_dock.isVisible():
            allowed = False  # a hidden Context has nowhere to glide from
        return self.policy.choose(gliding=self.gliding, motion_allowed=allowed)

    @property
    def gliding(self) -> bool:
        glide = self.glide
        return glide is not None and shiboken6.isValid(glide) and not glide.isHidden()

    # -- stacking ---------------------------------------------------------------

    def stack(self, key: TabKey, motion: Motion) -> None:
        chrome = self.chrome
        tab = self.viewer_tabs()[key]
        pane = tab.parts.list_pane
        dock, shell = chrome.context_dock, chrome.context_shell
        start = QRect(dock.geometry()) if dock.isVisible() else None
        if start is None and self.gliding:
            start = self.glide.painted_rect()
        if dock.isVisible() and self.context_width.user is not None:
            self.context_width.user = dock.width()  # where a dock drag ended
        width = self.width()
        keep = self._focus_inside(shell)
        dock.hide()
        self.holder.hold(shell)
        self.stacked_key = key
        self.placement = Placement.STACKED
        self._set_list_style(tab, True)
        pane.set_stacked(True)
        self.work.override_dragged = self.column_dragged
        self.work.set_context_height(pane.stacked_list_height())
        self.work.apply(width)
        self.work.column.layout().activate()
        chrome.window.layout().activate()
        if keep is not None:
            keep.setFocus()
        end = self.holder_rect()
        self._move(start, end, motion, top_line_at_end=True, min_top=end.top())

    def unstack(self, motion: Motion, *, dock_visible: bool) -> None:
        """Give Context back to its dock (shown or not); ``reconcile`` gives back the list width."""

        chrome = self.chrome
        key = self.stacked_key
        if key is None:
            return
        tab = self.viewer_tabs().get(key)
        dock, shell = chrome.context_dock, chrome.context_shell
        start = self.holder_rect() if self.holder.isVisible() else None
        if self.gliding:
            start = self.glide.painted_rect()
        keep = self._focus_inside(shell)
        width = self.width()
        self.holder.release()
        self.work.set_context_height(None)
        self.stacked_key = None
        self.placement = Placement.DOCK
        self.work.override_dragged = None
        dock.setWidget(shell)
        if tab is not None:
            tab.parts.list_pane.set_stacked(False)
            self._set_list_style(tab, False)
        if dock_visible:
            dock.show()
            chrome.window.layout().activate()
            chrome.size_context_dock(width)
        chrome.window.layout().activate()
        if keep is not None and keep.isVisible():
            keep.setFocus()
        if dock_visible:
            self._move(start, dock.geometry(), motion, top_line_at_end=False, min_top=None)
        else:
            self._end_glide()

    def restack(self, key: TabKey, switch: Callable[[], None] | None) -> None:
        """Stacked, and stacked again: the same tab (new rows), or another short
        list (change 1). The holder keeps the panel and stays shown."""

        old = self.viewer_tabs().get(self.stacked_key) if self.stacked_key is not None else None
        tab = self.viewer_tabs()[key]
        if old is not None and old is not tab:
            old.parts.list_pane.set_stacked(False)
            self._set_list_style(old, False)
        if switch is not None:
            switch()
        self.stacked_key = key
        self._set_list_style(tab, True)
        tab.parts.list_pane.set_stacked(True)
        self.fit_holder()
        self.work.apply(self.width())

    def fit_holder(self) -> None:
        """The rows keep their height and Context takes the rest of the column
        (rows replaced, the column's height changed)."""

        key = self.stacked_key
        tab = self.viewer_tabs().get(key) if key is not None else None
        if tab is None or self.placement is not Placement.STACKED:
            return
        self.work.set_context_height(tab.parts.list_pane.stacked_list_height())
        if self.gliding:
            self.work.column.layout().activate()
            rect = self.holder_rect()
            if self.glide.end != rect and self.glide.end.left() == rect.left():
                # Gliding into this holder (the same left edge): follow it.
                self.glide.follow(rect, min_top=rect.top())

    def holder_rect(self) -> QRect:
        """The holder in window coordinates (the glide is a window child)."""

        return QRect(self.holder.mapTo(self.chrome.window, QPoint(0, 0)), self.holder.size())

    def column_dragged(self, width: int) -> None:
        """A drag of the list column while stacked sets the Context width, as a dock drag does.

        It is not the list width (Q6): that comes back when the stack ends.
        """

        if self.stacked_key is None:
            return
        self.context_width.user = width

    def width(self) -> int:
        """The Context width, the same in every placement."""

        return self.context_width.width()

    # -- helpers ----------------------------------------------------------------

    @staticmethod
    def _set_list_style(tab: ViewerTab, stacked: bool) -> None:
        """One surface with Context (board 8, S1): set once per placement."""

        tree = tab.list
        if bool(tree.property("stacked")) == stacked:
            return
        tree.setProperty("stacked", stacked)
        tree.style().unpolish(tree)
        tree.style().polish(tree)

    @staticmethod
    def _focus_inside(panel: QWidget) -> QWidget | None:
        focus = QApplication.focusWidget()
        return focus if focus is not None and panel.isAncestorOf(focus) else None

    def _rise(self, widget: QWidget) -> None:
        widget.raise_()
        under = self.chrome.drawer.stay_under() if self.chrome.drawer.stay_under is not None else None
        if under is not None and under.isVisible():
            widget.stackUnder(under)

    def _move(self, start: QRect | None, end: QRect, motion: Motion, *, top_line_at_end: bool,
              min_top: int | None) -> None:
        if motion is Motion.AT_ONCE or start is None or start == end:
            self._end_glide()
            return
        # A describe just before the move (J1) leaves the panel's rows with
        # pending layouts: apply them, so the picture has the new rows in place.
        QApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)
        picture = (self.holder if top_line_at_end else self.chrome.context_dock).grab()
        palette = current_palette()
        if self.gliding:
            self.glide.retarget(end, picture, top_line_at_end=top_line_at_end, min_top=min_top)
            return
        self.glide = PanelGlide(self.chrome.window, start, end, picture, backdrop=QColor(palette.background),
                                line=QColor(palette.border), top_line_at_end=top_line_at_end, min_top=min_top,
                                on_finished=self.policy.note_settled)
        self._rise(self.glide.backdrop)
        self._rise(self.glide)

    def _end_glide(self) -> None:
        glide, self.glide = self.glide, None
        if glide is not None and shiboken6.isValid(glide):
            glide.dismiss()

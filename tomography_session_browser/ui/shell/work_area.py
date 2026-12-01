"""The work area: the scope line and the tabs on the left, one list column on the right.

List column D1 (plan ``LIST_COLUMN_D1_PLAN_2026-11-27.md`` section 5). The
column holds one slot per review tab in a ``QStackedLayout``; each tab builds
its list in its own slot, in place. Under the slots is the one holder for
Context stacked under a short list (D9 V4, P11 C): a plain member of the
column's layout, hidden until ``set_context_height``. ``WorkArea`` is passive geometry and the
one writer of the column's visibility and of the splitter's sizes: it does
not run a tab change (``ContextController.on_tab_changed`` does), and Context
and Focus give it their widths through ``apply``.

One list width serves every tab (Q1), for the window's lifetime. Only a drag
of the list writes it. QSplitter's stretch factors (1, 0) keep that width
through a resize, a hide and a show, so no second copy is kept.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QSplitter, QStackedLayout, QVBoxLayout, QWidget
import shiboken6

from tomography_session_browser.presentation.design_tokens import (COMPACT_WORK_AREA_HEIGHT_PX, LIST_COLUMN_MIN_WIDTH_PX,
                                                                   LIST_COLUMN_WIDTH_PX, SPACE_S, SPACE_XS)
from tomography_session_browser.presentation.tab_keys import TabKey
from tomography_session_browser.ui.motion import veil
from tomography_session_browser.ui.motion.fade import PageFade
from tomography_session_browser.ui.motion.tokens import PAGE_FADE_START_OPACITY
from tomography_session_browser.ui.theme import current_palette, mark_theme_region
from tomography_session_browser.ui.viewer.list_chrome import ListBand
from tomography_session_browser.ui.widgets.context_header import ContextHeader
from tomography_session_browser.ui.widgets.panel_holder import PanelHolder

#: The hairline between the left column and the list: 1 px drawn, 7 px to drag.
HANDLE_WIDTH_PX = 7
#: Events on the scope line or the tab bar that can move the header rows.
BAND_EVENTS = frozenset({QEvent.Type.Move, QEvent.Type.Resize, QEvent.Type.Show})


def page_inset(work_area_height: int) -> int:
    """The inset of every page and the tab bar (Q5): 8 px, or 4 px when the work area is short."""

    return SPACE_XS if 0 < work_area_height < COMPACT_WORK_AREA_HEIGHT_PX else SPACE_S


def reserved_list_width(total: int, left_min: int, column_min: int, preferred: int) -> int:
    """The list column's width in a work area ``total`` wide. Pure.

    The preference, clamped to what the left column's minimum leaves, and to
    the column's own minimum while that fits. Tab fitting reserves this width
    whether or not the column shows (Q3a), so the tabs never move with it.
    """

    room = max(0, total - HANDLE_WIDTH_PX - left_min)
    return max(min(column_min, room), min(preferred, room))


class ListSlots(QStackedLayout):
    """The slots. While Context stands under the list, only the shown slot's
    minimum height counts: the hidden slots' minimums would push Context off
    the column."""

    def __init__(self) -> None:
        super().__init__()
        self.context_under = False

    def minimumSize(self) -> QSize:  # noqa: N802 - Qt signature
        size = super().minimumSize()
        current = self.currentWidget()
        if self.context_under and current is not None:
            size.setHeight(current.minimumHeight() or current.minimumSizeHint().height())
        return size

    def hasHeightForWidth(self) -> bool:  # noqa: N802 - Qt signature
        return not self.context_under and super().hasHeightForWidth()


class WorkArea(QSplitter):
    """The central widget: ``left`` (scope line and tabs), then the list ``column``."""

    #: The width or height changed: the tabs, the scope line and the page insets fit again.
    resized = Signal()
    #: The width reserved for the column changed without a resize (Context
    #: stacking or leaving, Focus): the tabs and the scope line fit again.
    reservation_changed = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setObjectName("workArea")  # The hairline separator (stylesheets/tomograms.py).
        self.setHandleWidth(HANDLE_WIDTH_PX)
        self.setChildrenCollapsible(False)
        self.left = QWidget(self)
        self.left.setObjectName("workAreaLeft")
        left_layout = QVBoxLayout(self.left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(0)
        self.column = QWidget(self)
        self.column.setObjectName("listColumn")
        column_layout = QVBoxLayout(self.column)
        column_layout.setContentsMargins(0, 0, 0, 0)
        column_layout.setSpacing(0)
        # A child layout, so each slot stays a child of the column.
        self.stack = ListSlots()
        self.stack.setContentsMargins(0, 0, 0, 0)
        column_layout.addLayout(self.stack, stretch=1)
        #: Context under a short list: one line between the list and Context.
        self.context_holder = PanelHolder(self.column, object_name="contextStackedHolder", margins=(0, 1, 0, 0))
        column_layout.addWidget(self.context_holder)
        # One explicit minimum: a stacked layout would take its largest slot's.
        self.column.setMinimumWidth(LIST_COLUMN_MIN_WIDTH_PX)
        self.addWidget(self.left)
        self.addWidget(self.column)
        self.setStretchFactor(0, 1)
        self.setStretchFactor(1, 0)
        self.setCollapsible(0, False)
        self.setCollapsible(1, False)
        self.column.hide()
        self.slots: dict[TabKey, QWidget] = {}
        self.tabs: dict[TabKey, QWidget] = {}
        #: Pages with no list column (Summary): no list width is kept for them.
        self.without_list: set[TabKey] = set()
        self.current_key: TabKey | None = None
        #: Whether the current tab had nothing to list when the tabs last fitted.
        self.current_empty = False
        #: The one list width (Q1): only a drag of the list writes it.
        self.list_width = LIST_COLUMN_WIDTH_PX
        #: A width Context (stacked) or Focus gives the column for now; None is the list width.
        self.override: int | None = None
        #: Told of a drag while an override applies (stacked Context's own width).
        self.override_dragged: Callable[[int], None] | None = None
        self.fade: PageFade | None = None
        self.inset: int | None = None
        #: Where the scope line and the tab bar sit (``track_band``); None until measured.
        self.band: ListBand | None = None
        self.band_sources: tuple[ContextHeader, QWidget] | None = None
        self.setSizes([max(1, self.width() - LIST_COLUMN_WIDTH_PX), LIST_COLUMN_WIDTH_PX])
        self.splitterMoved.connect(self._dragged)

    # -- slots ------------------------------------------------------------------

    def add_slot(self, key: TabKey) -> QWidget:
        """The slot a review tab builds its list in, before the tab is made."""

        slot = QWidget(self.column)
        slot.setObjectName("listSlot")
        layout = QVBoxLayout(slot)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.stack.addWidget(slot)
        self.slots[key] = slot
        # Restyled at a theme switch while on screen, else when next shown.
        mark_theme_region(slot)
        return slot

    def add_page_without_list(self, key: TabKey) -> None:
        """A tab with no list column (Summary): its tabs fit the whole work area."""

        self.without_list.add(key)

    def keeps_list_width(self, key: TabKey | None) -> bool:
        """Whether the tabs keep the list column's width on ``key`` (Q3a).

        Summary has no list, and a tab with nothing to list (an empty scope,
        no filter) has none either: their tabs run to the work area's edge.
        A collapsed one-row list keeps the width (Q3a).
        """

        return key not in self.without_list and not self.tab_list_empty(key)

    def tab_list_empty(self, key: TabKey | None) -> bool:
        tab = self.tabs.get(key) if key is not None else None
        return tab is not None and tab.list_empty()

    def attach(self, key: TabKey, tab: QWidget) -> None:
        """Follow a tab's answer to "is a list wanted?" while it is the current tab."""

        self.tabs[key] = tab
        tab.list_wanted_changed.connect(lambda key=key: self._wanted_changed(key))
        if self.band is not None:
            tab.set_list_band(self.band)

    def _wanted_changed(self, key: TabKey) -> None:
        if key == self.current_key:
            self.set_column_shown(self.tabs[key].list_wanted())
            empty = self.tab_list_empty(key)
            if empty != self.current_empty:
                # The tabs gain or lose the list width: they fit again.
                self.current_empty = empty
                self.reservation_changed.emit()

    def show_slot(self, key: TabKey | None) -> None:
        self.current_key = key
        slot = self.slots.get(key) if key is not None else None
        if slot is not None and self.stack.currentWidget() is not slot:
            self.stack.setCurrentWidget(slot)

    def set_column_shown(self, shown: bool) -> None:
        """Show or hide the column and its handle; QSplitter keeps the width meanwhile."""

        if self.column.isHidden() == shown:
            self.column.setVisible(shown)

    def column_shown(self) -> bool:
        return not self.column.isHidden()

    def switch_to(self, key: TabKey | None) -> None:
        """Steps 4's last part (plan 5.4): the slot, the column's visibility."""

        self.show_slot(key)
        tab = self.tabs.get(key) if key is not None else None
        self.set_column_shown(tab is not None and tab.list_wanted())
        # The tab change refits the tabs (refit_tabs_for_current).
        self.current_empty = self.tab_list_empty(key)

    # -- widths -----------------------------------------------------------------

    def preferred_width(self) -> int:
        return self.override if self.override is not None else self.list_width

    def left_minimum(self) -> int:
        return max(self.left.minimumWidth(), self.left.minimumSizeHint().width(), 0)

    def reserved_list_width(self, total: int | None = None) -> int:
        """The width the column takes, or would take when it shows (Q3a)."""

        total = self.width() if total is None else total
        return reserved_list_width(total, self.left_minimum(), LIST_COLUMN_MIN_WIDTH_PX, self.preferred_width())

    def left_column_width(self, total: int | None = None) -> int:
        """The scope line's and the tabs' width: the same whether or not the column shows."""

        total = self.width() if total is None else total
        return max(1, total - HANDLE_WIDTH_PX - self.reserved_list_width(total))

    def apply(self, width: int | None) -> None:
        """Give the column ``width``, or (None) the one list width. Writes sizes once, only on a change."""

        before = self.override
        self.override = width
        target = self.reserved_list_width()
        if width != before:
            # setSizes sends no resize to the work area, so nothing else refits.
            self.reservation_changed.emit()
        sizes = self.sizes()
        total = sum(sizes)
        if total <= 0 or len(sizes) != 2:
            return
        if self.column.isHidden():
            # A hidden pane's size is 0 here; QSplitter brings back what it
            # had, so write only when that differs from what the column needs.
            if self.column.width() == target:
                return
            self.setSizes([max(1, total - target), target])
            return
        if sizes[1] != target:
            self.setSizes([max(1, total - target), target])

    def _dragged(self, _position: int, _index: int) -> None:
        width = self.sizes()[1]
        if self.override is None:
            self.list_width = width
        elif self.override_dragged is not None:
            self.override = width
            self.override_dragged(width)

    def set_context_height(self, list_height: int | None) -> None:
        """Show the holder under the slots: the list keeps ``list_height``,
        Context the rest of the column. None hides it."""

        holder = self.context_holder
        if self.stack.context_under != (list_height is not None):
            self.stack.context_under = list_height is not None
            self.stack.invalidate()
        if list_height is None:
            holder.hide()
            return
        holder.setFixedHeight(max(0, self.height() - list_height))
        holder.show()

    # -- the header band ---------------------------------------------------------

    def track_band(self, header: ContextHeader, tab_bar: QWidget) -> None:
        """Line every list's heading up with ``header`` and its segments with ``tab_bar``.

        Both sit in the left column, the list column beside them; a move or a
        resize of either (a notes row, narrow crumbs, a font change) lines
        the lists up again.
        """

        self.band_sources = (header, tab_bar)
        for widget in (header, tab_bar, tab_bar.parentWidget()):
            if widget is not None:
                widget.installEventFilter(self)
        self.sync_band()

    def measure_band(self) -> ListBand | None:
        """The header rows from the top of the work area, or None while the tab bar has no size."""

        if self.band_sources is None:
            return None
        header, tab_bar = self.band_sources
        if tab_bar.height() <= 0 or not tab_bar.isVisibleTo(self.window()):
            return None
        top = tab_bar.mapTo(self.left, QPoint(0, 0)).y()
        centre = header.mapTo(self.left, QPoint(0, header.first_line_centre())).y()
        return ListBand(title_centre=centre, top=top, height=tab_bar.height())

    def sync_band(self) -> None:
        band = self.measure_band()
        if band is None or band == self.band:
            return
        self.band = band
        for tab in self.tabs.values():
            tab.set_list_band(band)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 - Qt API
        if self.band_sources is not None and event.type() in BAND_EVENTS:
            self.sync_band()
        return super().eventFilter(watched, event)

    # -- the rest ---------------------------------------------------------------

    def column_rect(self) -> QRect | None:
        """The column in window coordinates while it shows (the drawer, Focus, the movie window)."""

        column = self.column
        if column.isHidden() or not column.isVisible() or column.width() <= 0:
            return None
        return QRect(column.mapTo(self.window(), QPoint(0, 0)), column.size())

    def fade_in(self, key: TabKey | None) -> None:
        """The 110 ms veil on the incoming slot (Q4); one at a time, off with reduced motion.

        The veil is a sibling of the slot in the column, never a splitter child.
        """

        previous, self.fade = self.fade, None
        if previous is not None and shiboken6.isValid(previous):
            previous.dismiss()  # A veil that ended has deleted itself.
        slot = self.slots.get(key) if key is not None else None
        if slot is None or self.column.isHidden():
            return
        self.fade = veil(slot, QColor(current_palette().panel), start_opacity=PAGE_FADE_START_OPACITY)

    def page_inset(self) -> int:
        return page_inset(self.height())

    def apply_page_inset(self, pages: Mapping[TabKey, QWidget]) -> None:
        """One page inset for every page (Q5), from the work area's height."""

        inset = self.page_inset()
        if inset == self.inset:
            return
        self.inset = inset
        for page in pages.values():
            page.set_page_inset(inset)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt signature
        super().resizeEvent(event)
        self.resized.emit()

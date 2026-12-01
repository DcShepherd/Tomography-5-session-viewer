"""List pane for the image viewer."""
from __future__ import annotations
from tomography_session_browser.presentation.help_content import LocalBinding, InteractionKind
from collections.abc import Callable
from pathlib import Path
from typing import Any
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QHeaderView, QLayout, QMenu, QToolButton, QTreeWidgetItem, QVBoxLayout, QWidget
from tomography_session_browser.ui.widgets.focus_ring import OWN_RING_PROPERTY
from tomography_session_browser.ui.viewer.group_rows import list_rows_height

from tomography_session_browser.services.preview_sources import PreviewSources
from tomography_session_browser.domain.markers import ImageMarker
from tomography_session_browser.presentation.design_tokens import SPACE_S
from tomography_session_browser.presentation.status_meanings import row_status_meaning
from tomography_session_browser.presentation.viewer_items import singular_title_for_items as _singular_title_for_items, panel_title_for_items as _panel_title_for_items, summary_for_item as _summary_for_item, note_for_item, status_label_for_item as _status_label_for_item
from tomography_session_browser.presentation.empty_states import KIND_LOAD_FAILED, EmptyState, viewer_empty_state
from tomography_session_browser.ui.widgets.empty_state_panel import EmptyStatePanel
from tomography_session_browser.ui.motion import ItemHoverAnimator
from tomography_session_browser.ui.motion.selection import SelectionGlide
from tomography_session_browser.ui.theme import TIER_SUPPORTING, apply_tier
from tomography_session_browser.services.item_status import ItemListStatus, display_status_label, split_filter_query
from tomography_session_browser.ui.viewer.list_chrome import (ListBand, ListBandRow, ListHeading, ListPanel, inset_list_column,
                                                               mount_in_slot)
from tomography_session_browser.ui.viewer.list_filter_bar import ListFilterBar
from tomography_session_browser.ui.viewer.row_index import RowIndex
from tomography_session_browser.ui.file_actions import add_path_actions
from tomography_session_browser.ui.widgets.smooth_tree import SmoothScrollTree
from tomography_session_browser.ui.viewer.constants import LIST_NOTE_ROLE, LIST_PRIMARY_ROLE, LIST_STATUS_MEANING_ROLE, LIST_STATUS_ROLE, LIST_SUMMARY_ROLE, LIST_TAGS_ROLE, LIST_TOOLTIP_ROLE, PLAIN_PROVENANCE, VIEWER_CANVAS_MIN_WIDTH_PX, VIEWER_LIST_FLOOR_PX, VIEWER_OBJECT_ROLE, VIEWER_KEY_ROLE
from tomography_session_browser.ui.viewer.list_rows import brief_status, ViewerListDelegate, list_status_mark, status_tone, warning_count_text, warning_tooltip
from tomography_session_browser.ui.viewer.frame_ruler import set_tone
from typing import TYPE_CHECKING
from tomography_session_browser.presentation.design_tokens import ICON_STANDARD
from tomography_session_browser.ui.icons import icon_size
if TYPE_CHECKING:
    from tomography_session_browser.ui.viewer.mrc_loading import PreviewLoader
    from tomography_session_browser.ui.viewer.tab_selection import TabSelection
    from tomography_session_browser.ui.viewer.viewer_tab import ViewerTab


def list_presence(*, source_rows: int, filtered: bool, collapse_chosen: bool) -> tuple[bool, bool]:
    """Whether a viewer list is collapsed to its selector, and whether its column is wanted.

    ``source_rows`` counts the object rows the scope gave the list, not the
    rows its filter matches: zero matches never hide the controls that clear a
    filter. An active ``filtered`` (text, a segment or a summary restriction)
    also keeps an empty scope's controls in reach, and overrides a collapse.
    Returns ``(collapsed, wanted)``.
    """

    collapsed = collapse_chosen and source_rows == 1 and not filtered
    wanted = (source_rows > 0 or filtered) and not collapsed
    return collapsed, wanted


class ViewerListPane:
    """One ViewerTab's object list, its filter, the footer status line and the
    empty-state panel over the canvas.

    Lists ``selection``'s items, and reads ``loader``'s sources and status.
    """

    def __init__(self, view: ViewerTab, *, loader: PreviewLoader, selection: TabSelection) -> None:
        self.view = view
        self.loader = loader
        self.selection = selection
        self.item_status_for: Callable[[Any], ItemListStatus | None] | None = None
        # Supplied by the main window so an empty list can name its scope and
        # tell "nothing loaded" apart from "this scope has none of these".
        self.has_sessions = False
        self.scope_name = ""
        self.entity_label = ""
        self.empty_state_override: EmptyState | None = None

    def set_item_status_for(self, item_status_for: Callable[[Any], ItemListStatus | None] | None) -> None:
        """How each row's status is read (none: rows carry no status)."""

        self.item_status_for = item_status_for

    def set_empty_state_override(self, state: EmptyState | None) -> None:
        """Remember what the canvas should say (or nothing); ``refresh_empty_state_panel`` shows it."""

        self.empty_state_override = state

    def create_list_column(self, viewer_panel: QWidget) -> None:
        """Lay the list out in its panel, in the tab's slot of the list column (D1).

        The column's width is the work area's: one width for every tab, one
        explicit minimum. The page keeps the viewer's minimum.
        """

        list_panel = self.list_panel
        list_layout = QVBoxLayout(list_panel)
        list_layout.setContentsMargins(0, 0, 0, 0)
        list_layout.setSpacing(0)
        # The heading and the band run the column's full width, level with
        # the scope line and the tab bar; the rest keeps the column inset.
        list_layout.addWidget(self.heading)
        list_layout.addWidget(self.band)
        body = QVBoxLayout()
        inset_list_column(body)
        body.setSpacing(0)
        filter_wrap = QWidget(list_panel)
        filter_layout = QVBoxLayout(filter_wrap)
        filter_layout.setContentsMargins(0, SPACE_S, 0, SPACE_S)
        filter_layout.addWidget(self.filter_bar)
        body.addWidget(filter_wrap)
        body.addWidget(self.view.list, stretch=1)
        list_layout.addLayout(body, stretch=1)
        mount_in_slot(self.list_slot, list_panel)
        # The column's one minimum holds the tree at its floor; the entity
        # icon, an ordinary name and the longest common badge fit at the
        # default width (LIST_COLUMN_WIDTH_PX).
        self.view.list.setMinimumWidth(VIEWER_LIST_FLOOR_PX)
        viewer_panel.setMinimumWidth(VIEWER_CANVAS_MIN_WIDTH_PX)

    def create_widgets(self, list_slot: QWidget, status_segments: tuple[str, ...] = ("failed", "complete")) -> None:
        # Built in the tab's slot of the shared list column, in place (rule A2).
        self.list_slot = list_slot
        self.list_panel = ListPanel(list_slot, on_escape=self.view.close_overlay_panel)
        self.view.list = SmoothScrollTree(self.list_panel)
        self.view.list.setObjectName("viewerList")
        # The current row carries the keyboard ring (``ViewerListDelegate``).
        self.view.list.setProperty(OWN_RING_PROPERTY, True)
        # Every lookup of a row by its object goes through this, never a position.
        self.rows = RowIndex(self.view.list)
        self.view.list.setColumnCount(1)
        self.view.list.setHeaderHidden(True)
        self.view.list.setIconSize(icon_size(ICON_STANDARD))
        # A flat list: no row ever has children. The branch column it used to
        # reserve took the selection colour as a separate block beside the
        # row's own fill (plan C9), and cost the names 12 px.
        self.view.list.setRootIsDecorated(False)
        self.view.list.setIndentation(0)
        self.view.list.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.view.list.header().setStretchLastSection(False)
        self.view.list.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        list_delegate = ViewerListDelegate(self.view.list)
        list_delegate.hover_animator = ItemHoverAnimator(self.view.list)
        list_delegate.selection_glide = SelectionGlide(self.view.list)
        list_delegate.selection_glide.hover = list_delegate.hover_animator
        self.view.list.setItemDelegate(list_delegate)
        self.view.list.setAlternatingRowColors(False)
        self.view.list.setMouseTracking(True)
        self.view.list.currentItemChanged.connect(self.selection.item_changed)
        self.view.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.view.list.customContextMenuRequested.connect(self.context_menu)

        self.filter_bar = ListFilterBar(self.list_panel, offered=status_segments)
        self.filter_bar.query_changed.connect(self.on_query_changed)
        # The shared heading row (list column D1, L1b): the title and the toggle.
        self.heading = ListHeading("Items", self.list_panel)
        self.view.list_header = self.heading.title
        # The status segments stand in the band, level with the tabs.
        self.band = ListBandRow(self.list_panel)
        self.band.set_content(self.filter_bar.take_segments())
        self.create_collapse_controls()

    def set_band(self, band: ListBand) -> None:
        """Line the heading up with the scope line and the band with the tab bar."""

        self.heading.set_band(band)
        self.band.set_band(band)

    # ------------------------------------------------- a list of one, collapsed

    def path_menu(self, item: QTreeWidgetItem | None) -> QMenu | None:
        value = item.data(0, VIEWER_OBJECT_ROLE) if item is not None else None
        if value is None:
            return None
        menu = QMenu(self.view.list)
        path = self.loader.source_for_value(value).primary
        if path is None:
            action = menu.addAction("No image path recorded")
            action.setEnabled(False)
            action.setToolTip("This row has no recorded image file")
        else:
            add_path_actions(menu, path, path.name)
        return menu

    def context_menu(self, point) -> None:
        menu = self.path_menu(self.view.list.itemAt(point))
        if menu is not None:
            menu.exec(self.view.list.viewport().mapToGlobal(point))
            menu.deleteLater()

    def create_collapse_controls(self) -> None:
        """The toggle in the list's header, and the compact row that stands in for the list.

        The list stays by default (R8). Only while it holds exactly one object
        row may it be collapsed to a selector above the canvas, and the choice
        is this tab's, for the window's lifetime: nothing stores it.
        """

        self.list_collapsed = False
        #: Whether this tab wants the list column (list_presence); the work area shows it.
        self.wanted = False
        #: No object rows and no filter: the tab has nothing to list (the tabs run to the page edge).
        self.empty = True
        self.list_toggle = self.heading.toggle
        self.list_toggle.setToolTip("Hide the list: there is one item, and it stays selected")
        self.list_toggle.setAccessibleName("Hide the list")
        self.list_toggle.clicked.connect(lambda: self.set_list_collapsed(True))

        self.compact_row = QWidget(self.view)
        self.compact_row.setObjectName("viewerCompactSelector")
        layout = QHBoxLayout(self.compact_row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACE_S)
        self.compact_heading = QLabel("", self.compact_row)
        self.compact_heading.setObjectName("viewerCompactHeading")
        apply_tier(self.compact_heading, TIER_SUPPORTING)
        layout.addWidget(self.compact_heading)
        self.compact_selector = QToolButton(self.compact_row)
        self.compact_selector.setObjectName("viewerCompactItem")
        self.compact_selector.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.compact_selector.setMenu(QMenu(self.compact_selector))
        layout.addWidget(self.compact_selector)
        # The row's status, drawn as Context's pill (Q2): with the list
        # collapsed, nothing else on the page says it.
        self.compact_status = QLabel("", self.compact_row)
        self.compact_status.setObjectName("viewerChipStatus")
        self.compact_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.compact_status.setVisible(False)
        layout.addWidget(self.compact_status)
        layout.addStretch(1)
        self.show_list_button = QToolButton(self.compact_row)
        self.show_list_button.setObjectName("viewerShowList")
        self.show_list_button.setText("Show list")
        self.show_list_button.setAccessibleName("Show the list")
        self.show_list_button.clicked.connect(lambda: self.set_list_collapsed(False))
        layout.addWidget(self.show_list_button)
        self.compact_row.setVisible(False)

    def set_list_collapsed(self, collapsed: bool) -> None:
        """Remember the choice for this tab, and apply it if the list holds one row."""

        self.list_collapsed = collapsed
        self.sync_collapse()
        (self.show_list_button if collapsed else self.view.list).setFocus(Qt.FocusReason.OtherFocusReason)
        self.view.rows_replaced.emit()

    # ------------------------------------------- stacked Context (D9 V4)

    def list_shown(self) -> bool:
        """The list is wanted with rows (not collapsed, not empty): the column shows it."""

        return self.wanted and next(iter(self.rows.object_rows()), None) is not None

    def stacked_list_height(self) -> int:
        """The height the list column needs to show every row, from the fixed
        row heights rather than painted geometry: its header, the filter and
        segments, each object row and each group header or divider row.

        Every row counts, shown or hidden, so filter typing and segment
        clicks never change the answer.
        """

        tree = self.view.list
        rows = list_rows_height(tree.topLevelItem(index) for index in range(tree.topLevelItemCount()))
        return self.list_chrome_height() + rows + 2 * tree.frameWidth()

    def list_chrome_height(self) -> int:
        """The header row and the filter above the tree, from their size hints."""

        def height(layout: QLayout) -> int:
            margins = layout.contentsMargins()
            total = margins.top() + margins.bottom()
            for index in range(layout.count()):
                item = layout.itemAt(index)
                widget, inner = item.widget(), item.layout()
                if inner is not None:
                    total += height(inner)
                elif widget is not None and widget is not self.view.list and not widget.isHidden():
                    # Within its limits: the heading and the band take fixed
                    # heights from the header rows, which the hint ignores.
                    total += widget.sizeHint().boundedTo(widget.maximumSize()).expandedTo(widget.minimumSize()).height()
            return total

        return height(self.list_panel.layout())

    def set_stacked(self, stacked: bool) -> None:
        """While Context stands under the list (its height fixed by the column),
        the tree may give up all of its rows' height to a line the filter adds
        above it ("2 of 5 shown"), so Context never moves while the user filters.
        An explicit minimum replaces the tree's size hint's."""

        self.view.list.setMinimumHeight(1 if stacked else 0)

    def sync_collapse(self) -> None:
        """Show the list, or its compact row, as this tab's rows and choice say.

        The toggle is there only while the list holds exactly one object row;
        with none or several the list is shown, and the choice waits for the
        next time this tab holds one.
        """

        rows = list(self.rows.object_rows())
        collapsed, wanted = list_presence(source_rows=len(rows), filtered=self.filter_bar.is_filtered(),
                                          collapse_chosen=self.list_collapsed)
        self.list_toggle.setVisible(len(rows) == 1)
        self.compact_row.setVisible(collapsed)
        empty = not rows and not self.filter_bar.is_filtered()
        if (wanted, empty) != (self.wanted, self.empty):
            # The work area shows or hides the column (list column D1), and
            # refits the tabs when the tab gains or loses its last row.
            self.wanted, self.empty = wanted, empty
            self.view.list_wanted_changed.emit()
        if collapsed:
            row = rows[0]
            name = str(row.data(0, LIST_PRIMARY_ROLE) or row.text(0))
            self.compact_heading.setText(_singular_title_for_items(self.selection.items))
            self.compact_selector.setText(name)
            self.compact_selector.setToolTip(f"{name}: the one item in this list")
            self.show_compact_status(str(row.data(0, LIST_STATUS_ROLE) or ""),
                                     str(row.data(0, LIST_STATUS_MEANING_ROLE) or ""))
            menu = self.compact_selector.menu()
            menu.clear()
            action = menu.addAction(name)
            action.setCheckable(True)
            action.setChecked(True)
        else:
            # The list was out of sight while the item was chosen: show it on its row.
            current = self.selection.current_value
            row = self.rows.row_for_value(current) if current is not None else None
            if row is not None and self.view.list.currentItem() is not row:
                blocked = self.view.list.blockSignals(True)
                try:
                    self.view.list.setCurrentItem(row)
                finally:
                    self.view.list.blockSignals(blocked)

    def show_compact_status(self, status: str, meaning: str = "") -> None:
        """The one row's status beside the selector; hidden when the row has none.

        Its tooltip gives Help's meaning of the row's typed status
        (``row_status_meaning``), so "Incomplete" says whether the row is
        partial or incomplete, which the word alone cannot (P13 T23).
        """

        chip = self.compact_status
        tooltip = (f"{status} — {meaning}" if meaning else status) if status else ""
        if chip.text() != status or chip.toolTip() != tooltip:
            chip.setText(status)
            chip.setToolTip(tooltip)
            chip.setAccessibleName(f"Status: {status}" if status else "")
        tone = status_tone(status) if status else "neutral"
        if chip.property("tone") != tone:
            # The list-row badge's tone, which the stylesheet colours, so a
            # failed item reads red here as in its row and follows a theme switch.
            chip.setProperty("tone", tone)
            style = chip.style()
            style.unpolish(chip)
            style.polish(chip)
        chip.setVisible(bool(status))

    # ----------------------------------------------------------------- query

    def query(self) -> str:
        """The list's filter, whole: the status tag a segment owns and the box's text."""

        return self.filter_bar.query()

    def set_query(self, text: str, *, notify: bool = True,
                  row_keys: frozenset[str] | None = None, scope_label: str = "") -> None:
        """Make ``text`` the filter; ``set_query("")`` clears all of it.

        ``notify=False`` is for a rebuild, which applies the filter itself once
        the rows exist, without the signal driving a refresh in its middle.
        """

        self.filter_bar.set_query(text, notify=notify, row_keys=row_keys, scope_label=scope_label)
        if not notify:
            self.filter_list()

    def on_query_changed(self, _query: str) -> None:
        self.filter_list()
        self.view.query_changed.emit(self.query())

    def filter_list(self, text: str | None = None) -> None:
        query = (self.query() if text is None else text).strip()
        # ``is:<tag>`` words match a row's status tags exactly (the status
        # segments and the dashboard's drill-downs use them); the rest is free text.
        parsed = split_filter_query(query)
        visible_count = 0
        total = 0
        in_scope_count = 0
        tag_counts: dict[str, int] = {}
        any_status = False
        for item in self.rows.object_rows():
            total += 1
            status = str(item.data(0, LIST_STATUS_ROLE) or "")
            any_status = any_status or bool(status)
            summary = str(item.data(0, LIST_SUMMARY_ROLE) or "")
            row_tags = item.data(0, LIST_TAGS_ROLE) or ()
            keys = self.filter_bar.row_keys
            in_scope = keys is None or item.data(0, VIEWER_KEY_ROLE) in keys
            if in_scope:
                in_scope_count += 1
                for tag in row_tags:
                    tag_counts[tag] = tag_counts.get(tag, 0) + 1
            matches = in_scope and parsed.matches(row_tags, item.text(0), status, summary, item.toolTip(0))
            item.setHidden(not matches)
            if matches:
                visible_count += 1
        self.rows.refresh_groups(failed_filtered="failed" in parsed.tags)
        # The segments say how many rows each status has, whatever the box says.
        self.filter_bar.set_segments_shown(any_status or not total)
        self.filter_bar.set_counts(tag_counts, in_scope_count)
        self.filter_bar.set_result(visible_count, total)
        self.sync_collapse()
        self.refresh_empty_state_panel()

    def refresh_filter_feedback(self, visible: int, total: int) -> None:
        """Retain the image while explaining when its canonical row is hidden."""
        filtered = self.filter_bar.is_filtered()
        messages = []
        if filtered and not visible:
            messages.append(f"No matching {self.current_entity_label().lower()}.")
        current = self.selection.current_value
        row = self.rows.row_for_value(current) if current is not None else None
        if filtered and row is not None and row.isHidden() and self.view.viewer.has_image():
            messages.append("Current image is outside this filter.")
        feedback = " ".join(messages)
        self.filter_bar.set_feedback(feedback)
        announced = (f"{visible} of {total} shown, filtered by {self.filter_bar.description()}"
                     if filtered else f"{total} shown")
        self.view.list_header.setAccessibleDescription(". ".join(part for part in (announced, feedback) if part))

    def item_status_for_value(self, value: Any) -> ItemListStatus | None:
        """The shared row status this tab shows for ``value``, if it lists it."""

        if self.item_status_for is None or self.rows.row_for_value(value) is None:
            return None
        return self.item_status_for(value)

    def has_same_items(self, items: list[Any]) -> bool:
        """True when ``items`` is the identical list this tab already shows."""

        if len(items) != len(self.selection.items):
            return False
        return all(new is old for new, old in zip(items, self.selection.items, strict=True))

    def decorate_row(self, tree_item: QTreeWidgetItem, value: Any, label: str) -> None:
        """Write a row's status chip, summary, tooltip and announced text.

        Shared by the full rebuild and by ``refresh_providers``, so a row's
        decoration can never be derived from one provider while its markers
        come from another.
        """

        list_status = self.item_status_for(value) if self.item_status_for is not None else None
        raw_status = list_status.status if list_status is not None else _status_label_for_item(value)
        status = display_status_label(raw_status) if raw_status else ""
        summary = list_status.summary if list_status is not None else _summary_for_item(value)
        tooltip = list_status.tooltip if list_status is not None else ""
        tooltip_text = tooltip or "\n".join(part for part in (label, summary, note_for_item(value)) if part)
        if list_status_mark(status) == "glyph" and "status:" not in tooltip_text.lower():
            # The row shows a glyph instead of the word (plan C6); name it here.
            tooltip_text = f"{tooltip_text}\nStatus: {status}"
        tree_item.setToolTip(0, tooltip_text)
        tree_item.setData(0, LIST_PRIMARY_ROLE, label)
        tree_item.setData(0, LIST_SUMMARY_ROLE, summary)
        tree_item.setData(0, LIST_STATUS_ROLE, status)
        tree_item.setData(0, LIST_STATUS_MEANING_ROLE, row_status_meaning(raw_status) if raw_status else "")
        note = note_for_item(value)
        tree_item.setData(0, LIST_NOTE_ROLE, note)
        tree_item.setData(0, LIST_TOOLTIP_ROLE, tooltip_text)
        tree_item.setData(0, LIST_TAGS_ROLE, sorted(list_status.tags) if list_status is not None else [])
        # A screen reader otherwise announces the label alone, dropping the
        # status chip and summary that are the point of the row.
        announced = ", ".join(part for part in (label, status, summary, note) if part)
        tree_item.setData(0, Qt.ItemDataRole.AccessibleTextRole, announced)

    def refresh_row_decorations(self) -> None:
        """Re-read every row's status without rebuilding the list."""

        for tree_item in self.rows.object_rows():
            value = tree_item.data(0, VIEWER_OBJECT_ROLE)
            label = str(tree_item.data(0, LIST_PRIMARY_ROLE) or tree_item.text(0))
            self.decorate_row(tree_item, value, label)
        self.view.list.viewport().update()

    def refresh_providers(
        self,
        sources_for: Callable[[Any], PreviewSources],
        *,
        markers_for: Callable[[Any], list[ImageMarker]] | None = None,
        item_status_for: Callable[[Any], ItemListStatus | None] | None = None,
        prepared_sources: dict[str, PreviewSources] | None = None,
    ) -> None:
        """Re-point the callbacks without tearing the list down.

        ``set_items`` rebuilds the rows *and* installs the marker/status
        providers, so a scope-unchanged rebuild used to be the only way to get
        fresh markers. This is that work without the teardown: the provider
        closures are replaced, the current image's overlay is repainted and
        every row's decoration is re-read, while selection, filter, frame and
        scroll position are untouched.

        Refreshing the rows matters as much as the markers. This path runs
        whenever ``has_same_items()`` reports the list is unchanged, so a
        re-derived status — a newly failed tilt series, a link that has since
        resolved — would otherwise repaint the overlay while leaving the row
        chips stating the previous answer, with nothing on screen to signal
        that the two disagreed.
        """

        self.loader.set_sources(sources_for, prepared_sources)
        if item_status_for is not None:
            self.item_status_for = item_status_for
        self.selection.use_markers_provider(markers_for)
        self.selection.refresh_marker_selection()
        self.refresh_row_decorations()
        # The filter matches on status and summary text, so re-apply it: the
        # visible set and the count must agree with the decorations just
        # written, not with the ones they replaced.
        self.filter_list()
        # Navigation buttons carry the resolver's verdict for the current row;
        # that verdict is derived from the same providers.
        self.view.parts.viewer_header.update_navigation_actions(self.selection.current_value)

    def set_scope_description(
        self,
        *,
        has_sessions: bool,
        scope_name: str,
        entity_label: str = "",
    ) -> None:
        """Tell this tab what scope and entity type it is showing.

        ``entity_label`` matters when the list is *empty*: the type cannot be
        inferred from zero items, and "No items in Sienna" is markedly less
        useful than "No search maps in Sienna".
        """

        self.has_sessions = has_sessions
        self.scope_name = scope_name or ""
        self.entity_label = entity_label or self.entity_label

    def current_entity_label(self) -> str:
        if self.selection.items:
            return _panel_title_for_items(self.selection.items)
        return self.entity_label or _panel_title_for_items(self.selection.items)

    def empty_state(self) -> EmptyState:
        """The state-specific empty experience for this tab right now."""

        return viewer_empty_state(
            has_sessions=self.has_sessions,
            total_items=self.rows.counts()[1],
            filter_text=self.filter_bar.description(),
            scope_name=self.scope_name,
            entity_label=self.current_entity_label(),
        )

    def show_empty_state(self, state: EmptyState) -> None:
        """Show a specific recovery state over an empty canvas."""

        self.empty_state_override = state
        self.refresh_empty_state_panel()

    def clear_empty_state_override(self) -> None:
        self.empty_state_override = None
        self.refresh_empty_state_panel()

    def refresh_empty_state_panel(self) -> None:
        """Show the panel only when there is genuinely nothing to look at.

        Deliberately does **not** cover a loaded image. Filtering the list to
        nothing while a valid preview is on screen is not an empty state — the
        image is real content, and hiding it behind a panel would destroy more
        information than the panel adds. The list explains a retained image
        outside its filter and keeps its count and Clear all filters action.

        The panel is for when the canvas itself has nothing: no session loaded,
        a scope holding none of this entity, or a filter applied before any
        preview resolved.
        """

        panel = getattr(self.view, "empty_state_panel", None)
        if panel is None:
            return
        visible_rows, total = self.rows.counts()
        self.refresh_filter_feedback(visible_rows, total)
        if self.view.viewer.has_image():
            self.set_empty_state_panel_visible(panel, False)
            return
        # Precedence between a zero-result filter and an override depends on
        # what the override is *about*.
        #
        # A failed load is about the whole scope, so it outranks the filter:
        # otherwise an unrelated search box could hide the Retry button and the
        # reason for it. A missing preview is about one row, and when the
        # filter matches nothing that row is not even in the list — announcing
        # it would describe something the reviewer cannot see, so the honest
        # "0 of N" wins there.
        override = self.empty_state_override
        filtered_to_nothing = self.filter_bar.is_filtered() and not visible_rows
        if override is not None and override.kind == KIND_LOAD_FAILED:
            state = override
        elif filtered_to_nothing:
            state = self.view.empty_state()
        elif override is not None:
            state = override
        elif visible_rows:
            self.set_empty_state_panel_visible(panel, False)
            return
        else:
            state = self.view.empty_state()
        panel.set_state(state)
        self.set_empty_state_panel_visible(panel, True)

    def set_empty_state_panel_visible(self, panel: EmptyStatePanel, visible: bool) -> None:
        panel.setVisible(visible)
        state = panel.state()
        duplicate = visible and state is not None and self.view.header_title.text_full() == state.title
        self.view.header_title.setVisible(not duplicate)
        # While the panel shows, it carries the message; the canvas text would
        # repeat it.
        self.view.viewer.set_placeholder_visible(not visible)
        # The zoom and export stack, Overlays, and the scale bar and legend act
        # on an image. Over an empty canvas they read "Fit" beside nothing and,
        # in a narrow viewer, sat on top of the panel's own text and buttons
        # (plan B6, C5). Keyed to this panel rather than to ``has_image()``: an
        # image still decoding is not an empty canvas, and hiding the controls
        # for every asynchronous load would make them flicker on each selection.
        controls = self.view.parts.canvas_controls
        for anchor in (controls.zoom_anchor, controls.overlay_anchor, controls.scale_bar_anchor):
            anchor.setVisible(not visible)

    def set_status(self, path: Path, slice_count: int, warnings: list[str], source: str) -> None:
        self.set_status_text(
            self.compact_path_status(source, path, slice_count=slice_count, warnings=warnings),
            tooltip=self.path_status_tooltip(source, path, warnings=warnings),
            tone="warn" if warnings else "",
            brief=brief_status("", warnings),
        )

    def set_status_text(self, text: str, *, tooltip: str | None = None, tone: str = "", brief: str = "") -> None:
        """The line under the canvas, for exceptions only (design review F7).

        A tilt series has no such line: its band says ``brief`` under the
        readout, and keeps the file, the path and each warning in the tooltip.

        It is the only place a JPEG fallback, an unreadable MRC or the image's
        parse warnings are said, so those take a tone (harmonisation A3). A
        plain MRC or image has nothing to flag: its name is the status bar's
        and the badge's, so empty text hides the line altogether.
        """

        band = self.view.parts.frame_scrubber.band
        if band is not None:
            band.set_message(brief, tooltip or text, tone)
            return
        self.view.status.setText(text)
        self.view.status.setToolTip(tooltip or text)
        self.view.status.setVisible(bool(text))
        set_tone(self.view.status, tone)

    def compact_path_status(
        self,
        source: str,
        path: Path,
        *,
        slice_count: int = 1,
        warnings: list[str] | None = None,
    ) -> str:
        # The frame is in the readout beside the scrubber.
        warning_text = warning_count_text(warnings or [])
        if not warning_text and source in PLAIN_PROVENANCE:
            return ""
        return f"{source}: {path.name}{warning_text}"

    def path_status_tooltip(
        self,
        source: str,
        path: Path,
        *,
        warnings: list[str] | None = None,
    ) -> str:
        """The file and its warnings. Not the frame: on the Tilt series tab the
        band's live sentence says it, once (P9.6, CC11)."""
        return f"{source}: {path}{warning_tooltip(warnings or [])}"


LOCAL_KEYS = (
    LocalBinding('viewer.list_pane.image-list-space', 'Image list', InteractionKind.KEYBOARD, ('Space',), 'Select the focused row'),
)

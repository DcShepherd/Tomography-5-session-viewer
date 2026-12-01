"""One ordered key list drives rows, compact selection and Previous/Next."""
from __future__ import annotations

from collections.abc import Callable, Iterable

from tomography_session_browser.domain.tomograms import Volume
from tomography_session_browser.presentation.formatting import shared_name_prefix
from tomography_session_browser.ui.widgets.link_button import link_button
from PySide6.QtCore import QRectF, QSize, Qt, Signal, QSignalBlocker, QModelIndex
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QLineEdit, QStyle, QStyledItemDelegate, QStyleOptionViewItem, QTreeWidgetItem, QVBoxLayout, QWidget, QMenu, QSizePolicy

from tomography_session_browser.presentation.tomogram_tabs import (SORTS, PreparedTomogramTab, TomogramRow,
                                                                   needs_attention, restored_sort, sort_metric, sorted_within_groups)
from tomography_session_browser.services.volume.render import calibrated_spacing
from tomography_session_browser.presentation.tomogram_calibration import tomogram_warnings
from tomography_session_browser.presentation.recorded_metrics import metric_number
from tomography_session_browser.presentation.tomogram_tag_filters import TagFilter
from tomography_session_browser.presentation.tomogram_list_filter import ListFilter, list_membership, keep_not_opened_membership
from tomography_session_browser.presentation.design_tokens import (SPACE_M, SPACE_S, STATUS_TONE_COLOURS,
                                                                   TYPE_BODY, TYPE_CAPTION, ThemePalette, readable_tone)
from tomography_session_browser.presentation.tomogram_state import ReviewSegment, TomogramViewState
from tomography_session_browser.presentation.tomogram_movie_history import NO_MOVIES
from tomography_session_browser.presentation.tomogram_versions import review_versions
from tomography_session_browser.presentation.viewer_entries import GroupHeader
from tomography_session_browser.ui.motion import ItemHoverAnimator, blend, veil
from tomography_session_browser.ui.motion.selection import SelectionGlide
from tomography_session_browser.ui.list_decorations import is_current_row, paint_row_card, paint_row_focus_ring, paint_row_line
from tomography_session_browser.ui.widgets.focus_ring import OWN_RING_PROPERTY, keyboard_focus_shown, ring_colour
from tomography_session_browser.ui.widgets.smooth_tree import SmoothScrollTree
from tomography_session_browser.ui.theme import current_palette
from tomography_session_browser.ui.icons import themed_icon
from tomography_session_browser.ui.tomograms.layout_controls import Versions
from tomography_session_browser.ui.tomograms.count_columns import CountColumns, capture_tooltip, film_tooltip
from tomography_session_browser.ui.viewer.constants import LIST_GROUP_SHOWN_ROLE, LIST_ROW_SINGLE_HEIGHT_PX, LIST_REFILL_VEIL_OPACITY, VIEWER_ENTRY_ROLE
from tomography_session_browser.ui.viewer.group_rows import make_group_row, paint_group_row
from tomography_session_browser.ui.viewer.list_chrome import (ListBand, ListBandRow, ListHeading, inset_list_column,
                                                               level_filter_row)
from tomography_session_browser.ui.viewer.list_rows import fit_list_name
from tomography_session_browser.ui.filter_key import FILTER_KEY
from tomography_session_browser.ui.shortcut_text import with_key
from tomography_session_browser.presentation.design_tokens import ICON_STANDARD
from tomography_session_browser.ui.widgets.field import style_field


class SelectorDelegate(QStyledItemDelegate):
    def initStyleOption(self, option, index) -> None:  # noqa: N802
        super().initStyleOption(option, index)
        option.textElideMode = Qt.TextElideMode.ElideMiddle


def row_tag(row: TomogramRow, stated_for: Callable[[Volume], float | None] = lambda _volume: None) -> tuple[str, str] | None:
    """The one exception a row shows inline, named; the row tooltip has the full text.

    A half set is not a review choice and cannot take a value, so it cannot ask for one.
    """
    if row.link.status == "ambiguous":
        return "Ambiguous link", "bad"
    if any(calibrated_spacing(volume, stated_for(volume)) is None
           for volume in review_versions(row.tomogram) if volume.grid is not None):
        return "No pixel size", "warn"
    if needs_attention(row, stated_for):
        count = len({*row.link.warnings, *row.tomogram.warnings, *tomogram_warnings(row.tomogram, stated_for)})
        return (f"{count} warnings" if count > 1 else "Warning"), "warn"
    return None


def row_value(row: TomogramRow, sort: str) -> str:
    """The sorted value as displayed; empty under Name or when not recorded."""
    metric = sort_metric(row, sort)
    return f"{metric_number(metric)} {metric.unit}" if metric is not None else ""


def name_colour(opened: bool, selected: bool, theme: ThemePalette) -> str:
    """A name not opened reads strong; an opened name goes grey as a whole (owner, 9 Nov 2026).

    The other lists mark state by weight only; this list also greys opened
    names. On the selection fill an opened name uses the body text colour, so
    it stays readable.
    """
    if opened:
        return theme.text if selected else theme.text_muted
    return theme.selection_text if selected else theme.text_strong


def group_name_prefixes(rows: Iterable[TomogramRow]) -> dict[str, str]:
    """The name start that every row of a group shares, which gives way first when a name does not fit.

    Taken from every row, not the rows on show, so a filter or a segment never
    changes how a name is cut.
    """
    names: dict[str, list[str]] = {}
    for row in rows:
        names.setdefault(row.group, []).append(row.tomogram.name)
    return {group: shared_name_prefix(group_names) for group, group_names in names.items()}


class ReviewRowDelegate(QStyledItemDelegate):
    """Rows as the other viewer lists draw them: the shared card and line
    (``list_decorations``) under the gliding selected card. The whole name is one colour: strong and bold when
    not opened, grey when opened (``name_colour``); an attention tag sits right."""

    def __init__(self, owner: TomogramList) -> None:
        super().__init__(owner)
        self.owner = owner
        self.selection_glide = SelectionGlide(owner.tree)
        self.selection_glide.hover = owner.hover_animator

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:  # noqa: N802 - Qt API
        entry = index.data(VIEWER_ENTRY_ROLE)
        if entry is not None:
            return super().sizeHint(option, index)
        return QSize(super().sizeHint(option, index).width(), LIST_ROW_SINGLE_HEIGHT_PX)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:  # noqa: N802 - Qt API
        entry = index.data(VIEWER_ENTRY_ROLE)
        if entry is not None:
            self.selection_glide.paint(painter, option.rect)
            paint_group_row(painter, option, index, entry)
            return
        key = index.data(Qt.ItemDataRole.UserRole)
        row = self.owner.rows.get(key) if isinstance(key, str) else None
        if row is None:
            return
        theme = current_palette()
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = option.rect.adjusted(0, 1, 0, -1)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hover = self.owner.hover_animator.progress(index)
        paint_row_card(painter, option.rect, blend(QColor(theme.panel), QColor(theme.surface_alt), hover))
        self.selection_glide.paint(painter, option.rect)
        paint_row_line(painter, option.rect, QColor(theme.border))
        if keyboard_focus_shown(option.widget) and is_current_row(option.widget, index):
            paint_row_focus_ring(painter, option.rect, ring_colour(option.widget))
        left, right = rect.left() + SPACE_M, rect.right() - SPACE_M
        if self.owner.counts.visible:
            self.owner.counts.paint(painter, option, key)
            right = self.owner.counts.left(option.rect) - SPACE_S
        value = row_value(row, self.owner.sort.currentText())
        if value:
            font = QFont(option.font)
            font.setPointSizeF(TYPE_CAPTION)
            painter.setFont(font)
            width = painter.fontMetrics().horizontalAdvance(value)
            painter.setPen(QColor(theme.text if selected else theme.text_muted))
            painter.drawText(QRectF(right - width, rect.top(), width, rect.height()),
                             Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, value)
            right -= width + SPACE_S
        tag = row_tag(row, self.owner.stated_for)
        if tag is not None:
            right = self.paint_tag(painter, option, rect, right, *tag) - SPACE_S
        opened = key in self.owner.opened
        font = QFont(option.font)
        font.setPointSizeF(TYPE_BODY)
        font.setWeight(QFont.Weight.Normal if opened else QFont.Weight.DemiBold)
        painter.setFont(font)
        width = max(16, right - left)
        name = fit_list_name(row.tomogram.name, painter.fontMetrics(), width, self.owner.name_prefixes.get(row.group, ""))
        painter.setPen(QColor(name_colour(opened, selected, theme)))
        painter.drawText(QRectF(left, rect.top(), width, rect.height()),
                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, name)
        painter.restore()

    @staticmethod
    def paint_tag(painter: QPainter, option: QStyleOptionViewItem, rect, right: int, text: str, tone: str) -> int:
        theme = current_palette()
        colour = getattr(theme, STATUS_TONE_COLOURS[tone])
        font = QFont(option.font)
        font.setPointSizeF(TYPE_CAPTION)
        painter.setFont(font)
        metrics = painter.fontMetrics()
        width, height = metrics.horizontalAdvance(text) + 2 * SPACE_S, metrics.height() + 4
        pill = QRectF(right - width, rect.center().y() - height / 2, width, height)
        painter.setPen(QPen(QColor(colour), 1))
        fill = QColor(colour)
        fill.setAlpha(26)
        painter.setBrush(fill)
        painter.drawRoundedRect(pill, height / 2, height / 2)
        painter.setPen(QColor(readable_tone(colour, theme.panel, theme.text_strong)))
        painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, text)
        return int(pill.left())


class TomogramList(QWidget):
    selected = Signal(str)
    query_changed = Signal(str)
    opened_changed = Signal(str, bool)
    filters_cleared = Signal()
    filter_restored = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("tomogramList")
        self.rows: dict[str, TomogramRow] = {}
        self.name_prefixes: dict[str, str] = {}
        self.opened: set[str] = set()
        self.stated_for: Callable[[Volume], float | None] = lambda _volume: None
        self.ordered_keys: tuple[str, ...] = ()
        self.membership: frozenset[str] | None = None
        self.tag_filter = TagFilter()
        self.tag_rows = lambda: {}
        self.route_keys: frozenset[str] | None = None
        self.scope_label = ""
        self.selected_key: str | None = None
        self.items_by_key: dict[str, QTreeWidgetItem] = {}
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        # The heading every list has (list column D1, L1b); this list never offers "Hide list".
        self.heading = ListHeading("Tomograms", self)
        column.addWidget(self.heading)
        # The review segments stand in the band, level with the tabs.
        self.band = ListBandRow(self)
        column.addWidget(self.band)
        layout = QVBoxLayout()
        inset_list_column(layout)
        layout.setContentsMargins(layout.contentsMargins().left(), SPACE_S, layout.contentsMargins().right(), 0)
        layout.setSpacing(SPACE_S)
        column.addLayout(layout, 1)
        self.segment = Versions(self, label=lambda text: text.replace(" · ", " "))
        for label, key in (("All", ReviewSegment.ALL), ("Not opened", ReviewSegment.NOT_OPENED),
                           ("Needs attention", ReviewSegment.ATTENTION)):
            self.segment.addItem(label, key)
        self.segment.setAccessibleName("Tomogram review segment")
        self.segment.setToolTip("Select which tomograms to show")
        self.segment.rebuild()
        self.segment.hide()
        self.segment.segments.setAccessibleName("Tomogram review segment")
        # Opening rows changes counts without changing the list or canvas width.
        self.segment.segments.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        for button in self.segment.buttons.buttons():
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.query = QLineEdit(self)
        self.query.setObjectName("viewerFilter")
        self.query.setPlaceholderText("Filter tomograms")
        self.query.setAccessibleName("Filter tomograms")
        self.query.setToolTip(with_key("Filter the tomograms by name", FILTER_KEY))
        style_field(self.query, search=True)
        self.sort = QComboBox(self)
        self.sort.setObjectName("tomogramSort")
        self.sort.addItems(SORTS)
        self.sort.setAccessibleName("Sort tomograms")
        self.sort.setToolTip("Sort each group. Residual: IMOD tiltalign mean, nm. Thickness: Warp estimate. "
                             "These are recorded values; they may not apply to this reconstruction.")
        self.sort_tooltip = self.sort.toolTip()
        self.sort.currentIndexChanged.connect(self.sort_changed)
        self.tree = SmoothScrollTree(self)
        self.hover_animator = ItemHoverAnimator(self.tree)
        self.tree.setObjectName("viewerList")
        # The current row carries the keyboard ring (``ReviewRowDelegate``).
        self.tree.setProperty(OWN_RING_PROPERTY, True)
        self.tree.setProperty("tomogramReview", True)
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(0)
        self.tree.setMouseTracking(True)
        self.tree.setItemDelegate(ReviewRowDelegate(self))
        # Right to left: the camera at the row's end, the film just left of it.
        self.counts = CountColumns(self, (("camera", "camera", capture_tooltip), ("film", "film", film_tooltip)))
        self.capture_column = self.counts.by_name["camera"]
        self.movie_column = self.counts.by_name["film"]
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.context_menu)
        self.compact = QComboBox(parent)
        self.compact.setObjectName("tomogramTitleSelector")
        self.compact.setPlaceholderText("Current tomogram is outside this filter")
        self.compact.setItemDelegate(SelectorDelegate(self.compact))
        self.compact.setLabelDrawingMode(QComboBox.LabelDrawingMode.UseDelegate)
        self.compact.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.compact.setAccessibleName("Tomogram selector")
        self.compact.currentIndexChanged.connect(self.compact_selected)
        self.tree.currentItemChanged.connect(self.tree_selected)
        self.query.textChanged.connect(self.filters_changed)
        self.segment.currentIndexChanged.connect(self.filters_changed)
        filters = QHBoxLayout()
        filters.setSpacing(SPACE_S)
        filters.addWidget(self.query, 1)
        filters.addWidget(self.sort)
        level_filter_row(self.sort)
        self.band.set_content(self.segment.segments)
        layout.addLayout(filters)
        self.result_line = QWidget(self)
        self.result_line.setObjectName("viewerResultLine")
        result_layout = QHBoxLayout(self.result_line)
        result_layout.setContentsMargins(0, 0, 0, 0)
        self.result = QLabel(self)
        self.route_chip = QWidget(self)
        self.route_chip.setObjectName("routeFilterChip")
        chip_layout = QHBoxLayout(self.route_chip)
        chip_layout.setContentsMargins(SPACE_S, SPACE_S, SPACE_S, SPACE_S)
        self.provenance = QLabel(self.route_chip)
        self.provenance.setWordWrap(True)
        self.provenance.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.remove_route_button = link_button("×", self.route_chip, tooltip="Remove only the Summary restriction")
        self.remove_route_button.setAccessibleName("Remove Summary restriction")
        self.remove_route_button.clicked.connect(self.remove_route)
        chip_layout.addWidget(self.provenance, 1)
        chip_layout.addWidget(self.remove_route_button)
        self.clear_button = link_button(parent=self)
        self.clear_button.setText("Clear all filters")
        self.clear_button.setToolTip("Clear all filters")
        self.clear_button.clicked.connect(self.clear_filters)
        result_layout.addWidget(self.result)
        result_layout.addStretch(1)
        result_layout.addWidget(self.clear_button)
        layout.addWidget(self.result_line)
        layout.addWidget(self.route_chip)
        layout.addWidget(self.tree, 1)
        self.refresh_theme()

    def set_band(self, band: ListBand) -> None:
        """Line the heading up with the scope line and the band with the tab bar."""

        self.heading.set_band(band)
        self.band.set_band(band)

    def install(self, payload: PreparedTomogramTab, *, rebuild: bool = True) -> None:
        self.rows = {row.tomogram.id: row for row in payload.rows}
        self.name_prefixes = group_name_prefixes(payload.rows)
        self.membership = None
        self.route_keys, self.scope_label = None, ""
        if rebuild:
            self.rebuild()

    def restore_arrival_filters(self, filters: ListFilter, membership: frozenset[str] | None) -> None:
        self.tag_filter = filters.tags
        self.route_keys = filters.route_keys.intersection(self.rows) if filters.route_keys is not None else None
        self.scope_label = filters.scope_label
        self.membership = membership.intersection(self.rows) if membership is not None else None
        with QSignalBlocker(self.query), QSignalBlocker(self.segment), QSignalBlocker(self.sort):
            self.query.setText(filters.query)
            self.set_segment(filters.segment)
            sort, notice = restored_sort(filters.sort)
            self.sort.setCurrentText(sort)
        self.set_ordering_notice(notice)
        self.rebuild()
        self.filter_restored.emit()

    def filters_changed(self) -> None:
        self.membership = None
        self.route_keys, self.scope_label = None, ""
        self.rebuild()
        self.query_changed.emit(self.query.text())

    def remove_route(self) -> None:
        self.membership = None
        self.route_keys, self.scope_label = None, ""
        self.rebuild()
        self.query_changed.emit(self.query.text())

    def clear_filters(self) -> None:
        self.tag_filter = TagFilter()
        self.filters_cleared.emit()
        with QSignalBlocker(self.query), QSignalBlocker(self.segment):
            self.query.clear()
            self.set_segment(ReviewSegment.ALL)
        self.filters_changed()

    def restrict(self, keys: frozenset[str], label: str) -> None:
        previous_route = self.route_keys
        self.route_keys = keys.intersection(self.rows)
        self.scope_label = label or "Summary"
        self.membership = (
            self.membership & self.route_keys
            if self.membership is not None and previous_route is None
            else None
        )
        self.rebuild()

    def sort_changed(self) -> None:
        # Sorting changes traversal, never the stable Not opened working set.
        self.set_ordering_notice("")
        self.rebuild()
        self.query_changed.emit(self.query.text())

    def set_ordering_notice(self, notice: str) -> None:
        self.sort.setToolTip(self.sort_tooltip + ("\n" + notice if notice else ""))
        self.sort.setAccessibleDescription(notice)

    def restore_filters(self, state: TomogramViewState, ordering_notice: str = "") -> str:
        sort, notice = restored_sort(state.sort)
        self.tag_filter = TagFilter()
        self.filter_restored.emit()
        same_membership = keep_not_opened_membership(self.filter_value(), ListFilter(state.query, state.segment, sort))
        self.route_keys, self.scope_label = None, ""
        with QSignalBlocker(self.query), QSignalBlocker(self.segment), QSignalBlocker(self.sort):
            self.query.setText(state.query)
            self.set_segment(state.segment)
            self.sort.setCurrentText(sort)
        self.set_ordering_notice(ordering_notice or notice)
        if not same_membership:
            self.membership = None
        self.rebuild()
        return sort

    def segment_key(self) -> ReviewSegment:
        return ReviewSegment(self.segment.currentData())

    def set_segment(self, key: ReviewSegment) -> None:
        self.segment.setCurrentIndex(self.segment.findData(key))

    def needs_attention(self, row: TomogramRow) -> bool:
        return needs_attention(row, self.stated_for)

    def row_tooltip(self, row: TomogramRow) -> str:
        return "\n".join((row.tomogram.name, row.link.explanation, *row.link.warnings, *row.tomogram.warnings,
                          *tomogram_warnings(row.tomogram, self.stated_for)))

    def stated_values_changed(self) -> None:
        """A stated value answers a calibration warning, so tags and counts follow it.

        The rows stay: the row being corrected must not leave the list that Next walks.
        """
        for key, item in self.items_by_key.items():
            item.setToolTip(0, self.row_tooltip(self.rows[key]))
        self.refresh_counts()
        self.tree.viewport().update()

    def filter_value(self) -> ListFilter:
        return ListFilter(self.query.text(), self.segment_key(), self.sort.currentText(), self.route_keys, self.scope_label, self.tag_filter)

    def rebuild(self) -> None:
        result = list_membership(self.rows, self.filter_value(), self.membership, self.opened,
                                 tag_rows=self.tag_rows() if self.membership is None and self.tag_filter.active else None,
                                 stated_for=self.stated_for)
        self.membership, keys = result.working_set, result.ordered_keys
        self.ordered_keys = keys
        shown: dict[str, int] = {}
        for key in keys:
            shown[self.rows[key].group] = shown.get(self.rows[key].group, 0) + 1
        scroll = self.tree.verticalScrollBar().value()
        with QSignalBlocker(self.tree), QSignalBlocker(self.compact):
            self.items_by_key.clear()
            self.tree.clear()
            self.compact.clear()
            group = None
            for key in keys:
                row = self.rows[key]
                if row.group != group:
                    group = row.group
                    heading = make_group_row(GroupHeader(group, shown[group]))
                    heading.setData(0, LIST_GROUP_SHOWN_ROLE, (shown[group], 0))
                    heading.setData(0, Qt.ItemDataRole.AccessibleTextRole, f"{group}, {shown[group]}")
                    self.tree.addTopLevelItem(heading)
                item = QTreeWidgetItem([row.tomogram.name])
                item.setData(0, Qt.ItemDataRole.UserRole, key)
                item.setToolTip(0, self.row_tooltip(row))
                font = item.font(0)
                font.setWeight(QFont.Weight.DemiBold if key not in self.opened else QFont.Weight.Normal)
                item.setFont(0, font)
                self.tree.addTopLevelItem(item)
                self.items_by_key[key] = item
                self.compact.addItem(row.tomogram.name, key)
                self.compact.setItemData(self.compact.count()-1, row.tomogram.name, Qt.ItemDataRole.ToolTipRole)
                if key == self.selected_key:
                    self.tree.setCurrentItem(item)
                    self.compact.setCurrentIndex(self.compact.count() - 1)
            if self.selected_key not in keys:
                self.tree.setCurrentIndex(QModelIndex())
                self.compact.setCurrentIndex(-1)
        # Restoring currentItem can start an eased scroll. A refill restores
        # its saved position synchronously, including the scroller's target.
        self.tree.executeDelayedItemsLayout()
        self.tree.scroller.scroll_to(scroll, animate=False)
        self.compact.setToolTip(self.compact.currentText())
        self.refresh_counts()
        veil(self.tree.viewport(), QColor(current_palette().panel), start_opacity=LIST_REFILL_VEIL_OPACITY)

    def filter_active(self) -> bool:
        """True when any filter narrows the list: search, segment, route or tags."""

        return (
            bool(self.query.text())
            or self.segment_key() != ReviewSegment.ALL
            or self.route_keys is not None
            or self.tag_filter.active
        )

    def refresh_counts(self) -> None:
        self.counts.reflow()
        # "n of N shown" says something only when a filter hides rows (D9 V2.4).
        filtered = self.filter_active()
        self.result.setText(f"{len(self.ordered_keys)} of {len(self.rows)} shown" if filtered else "")
        self.result.setVisible(filtered)
        self.provenance.setText(f"from {self.scope_label}" if self.route_keys is not None else "")
        self.route_chip.setVisible(self.route_keys is not None)
        self.clear_button.setVisible(filtered)
        # An empty line would still take a row gap: the rows start level with
        # an image tab's only while it is hidden (list column D1, Q8).
        self.result_line.setVisible(filtered)
        not_opened = sum(key not in self.opened for key in self.rows)
        self.segment.setItemText(0, f"All · {len(self.rows)}")
        self.segment.setItemText(1, f"Not opened · {not_opened}")
        self.segment.setItemText(2, f"Needs attention · {sum(self.needs_attention(row) for row in self.rows.values())}")
        self.segment.setItemData(0, f"Show all {len(self.rows)} tomograms. Bold names are not opened.",Qt.ItemDataRole.ToolTipRole)
        self.segment.setItemData(2, f"Show the {sum(self.needs_attention(row) for row in self.rows.values())} tomograms "
                                 "with warnings. Corrected tomograms stay until you change the filter.",
                                 Qt.ItemDataRole.ToolTipRole)
        self.segment.setItemData(1, f"Show the {not_opened} tomograms that you did not open. Opened tomograms stay "
                                 "until you change the filter.", Qt.ItemDataRole.ToolTipRole)
        self.segment.setToolTip(self.segment.currentData(Qt.ItemDataRole.ToolTipRole))
        self.segment.relabel()
        self.segment.sync()  # Restores also use a signal blocker around the combo.

    def refresh_theme(self) -> None:
        for index in range(self.sort.count()):
            self.sort.setItemIcon(index, themed_icon("arrow-up-down", size=ICON_STANDARD))
        for slot in self.counts.slots:
            slot.refresh_theme()
        self.counts.reflow()
        self.tree.viewport().update()

    def capture_anchor(self) -> tuple[str, int]:
        item = self.tree.itemAt(0, 0)
        while item is not None:
            key = item.data(0, Qt.ItemDataRole.UserRole)
            if key in self.items_by_key:
                return key, self.tree.visualItemRect(item).top()
            item = self.tree.itemBelow(item)
        return "", 0

    def restore_anchor(self, key: str, offset: int) -> None:
        item = self.items_by_key.get(key)
        if item is None:
            return
        top = self.tree.visualItemRect(item).top()
        self.tree.scroller.scroll_to(self.tree.verticalScrollBar().value() + top - offset, animate=False)

    def select(self, key: str) -> None:
        self.selected_key = key
        with QSignalBlocker(self.tree), QSignalBlocker(self.compact):
            item = self.items_by_key.get(key)
            if item is None:
                self.tree.setCurrentIndex(QModelIndex())
            else:
                self.tree.setCurrentItem(item)
                self.tree.scrollToItem(item)
            self.compact.setCurrentIndex(self.compact.findData(key))
            self.compact.setToolTip(self.compact.currentText())

    def mark_opened(self, key: str) -> None:
        changed = key not in self.opened
        self.opened.add(key)
        if changed:
            self.opened_changed.emit(key, True)
            item = self.items_by_key.get(key)
            if item is not None:
                font = item.font(0)
                font.setBold(False)
                item.setFont(0, font)
            self.refresh_counts()  # Keep the stable working membership.

    def tree_selected(self, item: QTreeWidgetItem | None) -> None:
        if item is not None:
            key = item.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(key, str):
                self.selected.emit(key)

    def compact_selected(self, index: int) -> None:
        key = self.compact.itemData(index)
        if isinstance(key, str):
            self.selected.emit(key)

    def context_menu(self, point) -> None:
        item = self.tree.itemAt(point)
        key = item.data(0, Qt.ItemDataRole.UserRole) if item is not None else None
        if not isinstance(key, str):
            return
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        menu.addAction("Captures", lambda: self.capture_column.requested.emit(key))
        movies = menu.addAction("Movies", lambda: self.movie_column.requested.emit(key))
        # Unknown while the count loads: the menu then says so itself.
        if self.movie_column.available and not self.movie_column.counts.get(key, 0):
            movies.setEnabled(False)
            movies.setToolTip(NO_MOVIES)
        action = menu.addAction("Mark as not opened")
        if menu.exec(self.tree.viewport().mapToGlobal(point)) is action:
            self.opened.discard(key)
            self.opened_changed.emit(key, False)
            self.rebuild()

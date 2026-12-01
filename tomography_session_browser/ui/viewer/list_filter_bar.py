"""A viewer list's filter: status segments, a text box, and the line that says what is shown.

The bar owns one canonical query (``is:failed violet``) behind ``query()`` and
``set_query()``. The segments show and set the one status tag they own; the box
is a view of the rest of the query, so any other tag (``is:missing-mdoc``) stays
visible as text and nothing the query asks for is hidden. The box's clear
button clears its text; Clear all filters and Escape clear the whole query.

Nothing outside the list pane touches the box: dashboard routes, history and
rebuilt lists all go through the query.
"""
from __future__ import annotations

from tomography_session_browser.ui.widgets.link_button import link_button
from collections.abc import Mapping

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QFont, QFontMetrics, QIcon, QKeySequence, QPainter, QPixmap, QResizeEvent, QShortcut, QShowEvent
from PySide6.QtWidgets import (QBoxLayout, QButtonGroup, QFrame, QHBoxLayout, QLabel, QLineEdit, QStyle,
                               QStyleOptionToolButton, QToolButton, QVBoxLayout, QWidget)

from tomography_session_browser.presentation.design_tokens import NORMAL_STATUS_GLYPHS, SPACE_S
from tomography_session_browser.presentation.formatting import short_count
from tomography_session_browser.services.item_status import SEGMENT_TAGS, join_filter_query, split_owned_tag
from tomography_session_browser.ui.theme import TIER_SUPPORTING, apply_tier
from tomography_session_browser.ui.viewer.list_rows import (LIST_STATUS_GLYPH_PX, paint_list_status_glyph,
                                                            status_badge_colors)
from tomography_session_browser.ui.widgets.elided_label import ElidedLabel
from tomography_session_browser.ui.filter_key import FILTER_KEY
from tomography_session_browser.ui.shortcut_text import with_key
from tomography_session_browser.ui.widgets.field import style_field

SEGMENT_LABELS = {"failed": "Failed", "incomplete": "Incomplete", "complete": "Complete", "missing": "Missing",
                  "with-acquisitions": "With acquisitions", "no-acquisitions": "No acquisitions"}
#: A status dot's diameter as a share of the glyph box (Failed, Incomplete and
#: Missing rows show a word pill and have no glyph; the PDF draws a dot, Q-P4-1).
SEGMENT_DOT_SHARE = 0.6
#: A row glyph's size in a segment as a share of the glyph box: the glyph
#: fills its box, so it would touch the count (Q-P4-3 native check).
SEGMENT_GLYPH_SHARE = 0.8


def segment_icon(tag: str, device_pixel_ratio: float) -> QIcon:
    """A status segment's mark in glyph mode: the row's glyph, or a dot in the status colour."""

    word = SEGMENT_LABELS[tag].lower()
    size = LIST_STATUS_GLYPH_PX
    pixmap = QPixmap(round(size * device_pixel_ratio), round(size * device_pixel_ratio))
    pixmap.setDevicePixelRatio(device_pixel_ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    box = QRectF(0, 0, size, size)
    if word in NORMAL_STATUS_GLYPHS:
        inner = size * SEGMENT_GLYPH_SHARE
        paint_list_status_glyph(painter, QRectF((size - inner) / 2, (size - inner) / 2, inner, inner), word)
    else:
        radius = size * SEGMENT_DOT_SHARE / 2
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(status_badge_colors(word)[0])
        painter.drawEllipse(box.center(), radius, radius)
    painter.end()
    return QIcon(pixmap)


class ListFilterBar(QWidget):
    """Segments, box and result line for one list."""

    query_changed = Signal(str)

    def __init__(self, parent: QWidget | None = None, *, offered: tuple[str, ...] = ("failed", "complete")) -> None:
        super().__init__(parent)
        self.setObjectName("viewerFilterBar")
        # The status tags a segment owns, in the order the segments are drawn.
        self._offered = tuple(tag for tag in SEGMENT_TAGS if tag in offered)
        self._status: str | None = None
        self._counts: dict[str, int] = {}
        self._total = 0
        #: "words" while every shown segment fits at its word width, else "glyphs" (J4).
        self._mode = "words"
        self._segments_wanted = True
        self.row_keys: frozenset[str] | None = None
        self.scope_label = ""
        self._syncing = False
        self._clear_button_hooked = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACE_S)

        self._segments = QFrame(self)
        self._segments.setObjectName("segmentedControl")
        self._segments.setAccessibleName("Status filter")
        row = QHBoxLayout(self._segments)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self._group = QButtonGroup(self._segments)
        self._group.setExclusive(True)
        self._buttons: dict[str | None, QToolButton] = {}
        for tag in (None, *self._offered):
            button = QToolButton(self._segments)
            button.setObjectName("segmentButton")
            button.setCheckable(True)
            button.setToolTip("Every item" if tag is None else f"Only {SEGMENT_LABELS[tag].lower()} items")
            button.clicked.connect(lambda _checked=False, chosen=tag: self._segment_chosen(chosen))
            self._group.addButton(button)
            row.addWidget(button)
            self._buttons[tag] = button
        # Never shown: it keeps the words-mode style, so the fit rule measures
        # the words as words mode draws them while the segments are glyphs.
        self._measure = QToolButton(self._segments)
        self._measure.setObjectName("segmentButton")
        self._measure.hide()
        layout.addWidget(self._segments)

        self.box = QLineEdit(self)
        self.box.setObjectName("viewerFilter")
        self.box.setPlaceholderText("Filter items")
        self.box.setToolTip(with_key("Filter this list by name, status, or summary", FILTER_KEY))
        self.box.setAccessibleName("Filter viewer items")
        style_field(self.box, search=True)
        self.box.textChanged.connect(self._box_changed)
        # Escape in the box clears the whole query (not only its text).
        self._escape = QShortcut(QKeySequence(Qt.Key.Key_Escape), self.box)
        self._escape.setProperty("helpBindingId", "image.filter.clear")
        self._escape.setWhatsThis("Clear all viewer filters")
        self._escape.setContext(Qt.ShortcutContext.WidgetShortcut)
        self._escape.activated.connect(lambda: self.set_query(""))
        layout.addWidget(self.box)

        self._line = QWidget(self)
        self._line.setObjectName("viewerResultLine")
        line = QHBoxLayout(self._line)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(SPACE_S)
        text = self._result_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(0)
        self._result = QLabel("", self._line)
        apply_tier(self._result, TIER_SUPPORTING)
        text.addWidget(self._result)
        self._provenance = ElidedLabel(mode=Qt.TextElideMode.ElideMiddle, parent=self._line, prefer_full_width=True)
        self._provenance.setTextFormat(Qt.TextFormat.PlainText)
        apply_tier(self._provenance, TIER_SUPPORTING)
        self._provenance.setVisible(False)
        text.addWidget(self._provenance)
        line.addLayout(text, stretch=1)
        self._clear = link_button(parent=self._line)
        self._clear.setText("Clear all filters")
        self._clear.setToolTip("Clear text, status and the summary's row restriction")
        self._clear.setAccessibleName("Clear all filters")
        self._clear.clicked.connect(lambda: self.set_query(""))
        line.addWidget(self._clear)
        layout.addWidget(self._line)
        self._line.setVisible(False)
        self.feedback = QLabel("", self)
        self.feedback.setObjectName("viewerFilterFeedback")
        self.feedback.setWordWrap(True)
        apply_tier(self.feedback, TIER_SUPPORTING)
        layout.addWidget(self.feedback)
        self.feedback.hide()
        self.set_counts({}, 0)

    def segment_buttons(self) -> tuple[QToolButton, ...]:
        """The status segments, in their drawn order: one Tab stop, arrows inside."""

        return tuple(self._buttons.values())

    # ------------------------------------------------------------------- query

    def query(self) -> str:
        """The whole query: the segment's status tag, then the box's text."""

        return join_filter_query(self._status, self.box.text())

    def set_query(self, text: str, *, notify: bool = True,
                  row_keys: frozenset[str] | None = None, scope_label: str = "") -> None:
        """Make ``text`` the query. ``set_query("")`` clears the status tag and the text."""

        status, rest = split_owned_tag(text, self._offered)
        self.row_keys = row_keys
        self.scope_label = scope_label if row_keys is not None else ""
        self._status = status
        self._syncing = True
        try:
            self.box.setText(rest)
        finally:
            self._syncing = False
        self._sync_segments()
        self._show_segments()
        self._line.setVisible(self.is_filtered())
        if notify:
            self.query_changed.emit(self.query())

    def _segment_chosen(self, tag: str | None) -> None:
        self._status = tag
        self._sync_segments()
        self._show_segments()
        self._line.setVisible(self.is_filtered())
        self.query_changed.emit(self.query())

    def _box_changed(self, _text: str) -> None:
        if self._syncing:
            return
        self._line.setVisible(self.is_filtered())
        self.query_changed.emit(self.query())

    # ----------------------------------------------------------------- display

    def is_filtered(self) -> bool:
        return bool(self.query()) or self.row_keys is not None

    def description(self) -> str:
        scope = f"From {self.scope_label or 'summary'}" if self.row_keys is not None else ""
        return " · ".join(part for part in (self.query(), scope) if part)

    def _sync_segments(self) -> None:
        for tag, button in self._buttons.items():
            button.setChecked(tag == self._status)

    def set_counts(self, counts: Mapping[str, int], total: int) -> None:
        """Each segment's count: the rows that carry its tag. A segment with
        none is hidden; the current one stays, to be undone (J4). "All" has no
        number: the tab gives the total (T17)."""

        self._counts = {tag: counts.get(tag, 0) for tag in self._offered}
        self._total = total
        for tag, button in self._buttons.items():
            count = total if tag is None else self._counts[tag]
            label = "All" if tag is None else SEGMENT_LABELS[tag]
            button.setAccessibleName(f"{label}, {count} items")
        self._show_segments()

    def set_segments_shown(self, shown: bool) -> None:
        """Hide the status segments of a list whose rows have no status; a chosen one stays to be undone."""

        self._segments_wanted = shown
        self._show_segments()

    def segment_count(self, tag: str | None) -> int:
        """The rows a segment stands for (``None``: every row)."""

        return self._total if tag is None else self._counts.get(tag, 0)

    def offered(self) -> tuple[str, ...]:
        """The status tags this list has a segment for, shown or not, in drawing order."""

        return self._offered

    def segment_mode(self) -> str:
        """``"words"`` or ``"glyphs"``: how the status segments are drawn now."""

        return self._mode

    def _shown_tags(self) -> list[str | None]:
        return [None, *(tag for tag in self._offered if self._counts.get(tag, 0) > 0 or tag == self._status)]

    def _word_text(self, tag: str | None) -> str:
        return "All" if tag is None else f"{SEGMENT_LABELS[tag]} {self._counts.get(tag, 0):,}"

    def _show_segments(self) -> None:
        """Show the segments with rows (and the current one), then fit them.

        With no status segment left, "All" alone has nothing to choose
        between, so the row hides (Q-P4-2).
        """

        shown = self._shown_tags()
        for tag, button in self._buttons.items():
            button.setVisible(tag in shown)
        self._segments.setVisible((self._segments_wanted or self._status is not None) and len(shown) > 1)
        self._fit_segments()

    def _word_width(self, button: QToolButton, text: str) -> int:
        """The width ``button`` asks for with ``text`` alone in words mode, as
        ``QToolButton.sizeHint`` measures it (on the hidden words-mode segment)."""

        probe = self._measure
        probe.ensurePolished()
        option = QStyleOptionToolButton()
        probe.initStyleOption(option)
        option.text, option.icon = text, QIcon()
        option.toolButtonStyle = Qt.ToolButtonStyle.ToolButtonTextOnly
        # In the checked segment's weight for every segment: a new choice
        # must not change the mode.
        font = QFont(button.font())
        font.setWeight(max(font.weight(), QFont.Weight.DemiBold))
        metrics = QFontMetrics(font)
        width = metrics.horizontalAdvance(text) + 2 * metrics.horizontalAdvance(" ")
        return probe.style().sizeFromContents(QStyle.ContentsType.CT_ToolButton, option,
                                              QSize(width, metrics.height()), probe).width()

    def _fit_segments(self) -> None:
        """Words while every shown segment fits at its word width, else glyphs
        for every status segment (J4). The test reads the word widths in both
        modes, so the mode cannot flip back and forth at one width."""

        frame = self._segments
        room = self.width() - (frame.width() - frame.contentsRect().width())
        shown = self._shown_tags()
        needed = sum(self._word_width(self._buttons[tag], self._word_text(tag)) for tag in shown)
        self._mode = "words" if needed <= room else "glyphs"
        self._apply_mode()

    def _apply_mode(self) -> None:
        glyphs = self._mode == "glyphs"
        ratio = self.devicePixelRatioF()
        for tag, button in self._buttons.items():
            if bool(button.property("glyphs")) != glyphs:
                button.setProperty("glyphs", glyphs)
                button.style().unpolish(button)
                button.style().polish(button)
            if tag is None:
                button.setText("All")
                button.setToolTip("Every item")
                continue
            label, count = SEGMENT_LABELS[tag], self._counts.get(tag, 0)
            if glyphs:
                # Short counts and tighter segments (QSS ``glyphs``) so that
                # four statuses fit the list column (Q-P4-3 a).
                button.setText(short_count(count))
                button.setIcon(segment_icon(tag, ratio))
                # Never taller than the text line: the row must not grow
                # when the bar changes mode.
                side = min(LIST_STATUS_GLYPH_PX, button.fontMetrics().height())
                button.setIconSize(QSize(side, side))
                button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
                button.setToolTip(f"{label}: {count:,}. Show only these items.")
            else:
                button.setText(self._word_text(tag))
                button.setIcon(QIcon())
                button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
                button.setToolTip(f"Only {label.lower()} items")

    def refresh_theme(self) -> None:
        """Draw the glyphs again in the new theme's colours."""

        self._apply_mode()

    def set_result(self, visible: int, total: int) -> None:
        """"Showing 2 of 20", on the line that is there only while a query is set."""

        self._result.setText(f"Showing {visible:,} of {total:,}")
        self._result.setAccessibleName(f"Showing {visible} of {total} items")
        provenance = f"From {self.scope_label}" if self.scope_label else ""
        self._provenance.setText(provenance)
        self._provenance.setAccessibleName(provenance)
        self._provenance.setVisible(bool(provenance))
        self._fit_result()

    def _fit_result(self) -> None:
        """Keep short scopes inline; long names get one separately elided line."""
        full = self._result.fontMetrics().horizontalAdvance(self._result.text())
        if self.scope_label:
            full += SPACE_S + self._provenance.fontMetrics().horizontalAdvance(self._provenance.text_full())
        available = self.width() - self._clear.sizeHint().width() - SPACE_S
        stacked = bool(self.scope_label) and full > available
        self._result_layout.setDirection(QBoxLayout.Direction.TopToBottom if stacked else QBoxLayout.Direction.LeftToRight)
        self._result_layout.setSpacing(0 if stacked else SPACE_S)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 - Qt API
        super().resizeEvent(event)
        self._fit_result()
        self._fit_segments()

    def take_segments(self) -> QFrame:
        """Hand the status segments to a row outside the bar (the list's band, level with the tabs).

        The bar still owns them: it shows, hides and fits them as before. The
        band is the bar's width, so the fit measures the same room.
        """

        self.layout().removeWidget(self._segments)
        return self._segments

    def set_entity(self, plural: str) -> None:
        self.box.setPlaceholderText(f"Filter {plural.lower()}")
        self.box.setAccessibleName(f"Filter {plural.lower()}")

    def set_feedback(self, text: str) -> None:
        """Explain the relation between the visible rows and the retained image."""
        self.feedback.setText(text)
        self.feedback.setVisible(bool(text))

    def result_text(self) -> str:
        """Full result/provenance text; empty while no query or restriction is set.

        Only the visible scope label is elided. The canonical string stays
        available to callers, accessibility, history and filter descriptions.
        """

        if not self._line.isVisibleTo(self):
            return ""
        return " · ".join(part for part in (self._result.text(), self._provenance.text_full()) if part)

    def status(self) -> str | None:
        """The status tag the chosen segment owns; ``None`` while All is chosen."""

        return self._status

    def segment_texts(self) -> list[str]:
        """The shown segments in word form, All first, in either mode: ``["All", "Failed 2", "Complete 18"]``."""

        return [self._word_text(tag) for tag in self._shown_tags()]

    def segment(self, tag: str | None) -> QToolButton:
        """The button of a segment (``None`` for All), for a caller that presses it."""

        return self._buttons[tag]

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802 - Qt signature
        super().showEvent(event)
        self._hook_clear_button()
        self._fit_segments()

    def _hook_clear_button(self) -> None:
        """Name Qt's text-only clear action; its normal signal preserves the query's other parts."""

        if self._clear_button_hooked:
            return
        for button in self.box.findChildren(QToolButton):
            button.setAccessibleName("Clear text")
            button.setToolTip("Clear text; keep the status and summary filters")
            self._clear_button_hooked = True

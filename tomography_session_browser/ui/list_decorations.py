"""Shared painting for tree/list row decorations.

The viewer lists and the Tomograms list draw each row as one card (2 px in
from every edge of the row, four round corners) over a one-device-pixel line
on the row's last device-pixel row, edge to edge with the card
(``row_card_rect``, ``paint_row_card``, ``paint_row_line``; D9 V3.4). Their
selected card is findable by its fill alone: the ``selection`` token is at
least 1.3:1 against the panel in both themes, so these lists draw no bar.

The project tree's selected row is also found by its fill alone (N1). Its
leading bar (``paint_selection_marker``) marks a cross-view highlight only
(H1).

It has to be painted rather than styled: Qt stylesheet ``::item`` rules apply
to every column of a row independently, so a ``border-left`` renders one
(radius-curved) arc per column. Item delegates can see ``index.column()``,
so they can draw exactly one bar per row.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen

from tomography_session_browser.presentation.design_tokens import MONO_FONT_NAME, RADIUS_BADGE, RADIUS_CONTROL, ThemePalette


#: Width of the marker in device-independent pixels.
SELECTION_MARKER_WIDTH = 3

#: Vertical inset so the bar reads as a rounded cap inside the row fill
#: rather than butting against the rows above and below.
SELECTION_MARKER_INSET = 3


#: A list row card's inset from each edge of its row (D9 V3.4).
ROW_CARD_MARGIN = 2


def row_card_rect(row_rect: QRect | QRectF) -> QRectF:
    """The card of a row: ``ROW_CARD_MARGIN`` in from every edge.

    Taken in floating point from the row's own edges, so the gaps above and
    below are equal (an integer ``QRect`` ends one pixel early).
    """

    margin = ROW_CARD_MARGIN
    return QRectF(row_rect).adjusted(margin, margin, -margin, -margin)


def paint_row_card(painter: QPainter, row_rect: QRect | QRectF, fill: QColor) -> None:
    """Fill a row's card with ``fill`` (hover, selection, or the glide's moving card)."""

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(fill)
    painter.drawRoundedRect(row_card_rect(row_rect), RADIUS_CONTROL, RADIUS_CONTROL)
    painter.restore()


def row_line_rect(row_rect: QRect | QRectF, device_pixel_ratio: float) -> QRectF:
    """One device pixel high, on the last whole device-pixel row of the row,
    from the card's left edge to its right edge."""

    card = row_card_rect(row_rect)
    ratio = max(float(device_pixel_ratio), 1.0)
    bottom = QRectF(row_rect).bottom()
    last_row = math.floor(bottom * ratio + 1e-6) - 1
    return QRectF(card.left(), last_row / ratio, card.width(), 1 / ratio)


def paint_row_line(painter: QPainter, row_rect: QRect | QRectF, colour: QColor) -> None:
    """The row's hairline: sharp (no antialiasing) at every device-pixel ratio."""

    device = painter.device()
    ratio = device.devicePixelRatioF() if device is not None else 1.0
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    painter.fillRect(row_line_rect(row_rect, ratio), colour)
    painter.restore()


def paint_row_focus_ring(painter: QPainter, row_rect: QRect | QRectF, colour: QColor) -> None:
    """The keyboard focus ring of a list row: it fills the card's margin, its
    inner edge on the card's edge and concentric with its corners (batch 3)."""

    from tomography_session_browser.ui.widgets.focus_ring import ring_path  # noqa: PLC0415 - focus_ring imports theme

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.fillPath(ring_path(QRectF(row_rect), RADIUS_CONTROL + ROW_CARD_MARGIN, inside=True), colour)
    painter.restore()


def is_current_row(view, index) -> bool:
    """Whether ``index`` is on ``view``'s current row."""

    current = view.currentIndex() if view is not None else None
    return current is not None and current.isValid() and current.row() == index.row() and current.parent() == index.parent()


def selection_marker_rect(row_rect: QRect) -> QRect:
    """Return the bar geometry for a row occupying ``row_rect``."""

    bar = QRect(row_rect).adjusted(0, SELECTION_MARKER_INSET, 0, -SELECTION_MARKER_INSET)
    bar.setWidth(SELECTION_MARKER_WIDTH)
    return bar


def paint_selection_marker(
    painter: QPainter,
    row_rect: QRect,
    palette: ThemePalette,
    *,
    strong: bool = False,
) -> None:
    """Draw the leading accent bar of a row.

    The project tree draws it for a cross-view highlight only (H1), with
    ``strong``: the deeper accent reserved for that highlight. A selected
    row has no bar (N1).
    """

    colour = QColor(palette.accent_strong if strong else palette.selection_marker)
    painter.fillRect(selection_marker_rect(row_rect), colour)


#: The palette slot each project badge is drawn in (harmonisation D3). The
#: letters and what they mean are ``project_tree.PROJECT_BADGE_MEANINGS``;
#: this only draws them, as a fixed-width tag rather than bare text.
PROJECT_BADGE_TONES: dict[str, str] = {
    "LS": "accent",
    "PR": "chart_grey",
    "AT": "chart_blue",
    "DC": "chart_grey",
    "!": "chart_amber",
}
#: One size for every badge, so a column of them lines up.
PROJECT_BADGE_SIZE = (26, 18)
#: Alpha (of 255) of a badge's fill behind its letters.
PROJECT_BADGE_FILL_ALPHA = 40


def is_project_badge(text: str) -> bool:
    return text in PROJECT_BADGE_TONES


def project_badge_rect(cell: QRectF | QRect, *, align_right: bool = True, right_inset: float = 2.0) -> QRectF:
    """The badge's rectangle inside ``cell``: vertically centred, ``right_inset``
    in from its right edge (a tree's badge column) or at its left (the legend)."""

    cell = QRectF(cell)
    width, height = PROJECT_BADGE_SIZE
    left = cell.right() - width - right_inset if align_right else cell.left()
    return QRectF(left, cell.center().y() - height / 2, width, height)


def paint_project_badge(painter: QPainter, rect: QRectF, badge: str, palette: ThemePalette) -> None:
    """Draw ``badge`` (LS, AT, DC, !) as a toned tag filling ``rect``."""

    tone = QColor(getattr(palette, PROJECT_BADGE_TONES[badge]))
    fill = QColor(tone)
    fill.setAlpha(PROJECT_BADGE_FILL_ALPHA)
    painter.save()
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(tone, 1.0))
        painter.setBrush(fill)
        painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), RADIUS_BADGE, RADIUS_BADGE)
        font = QFont(MONO_FONT_NAME)
        font.setPixelSize(11)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.setPen(QColor(palette.text_strong))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, badge)
    finally:
        painter.restore()

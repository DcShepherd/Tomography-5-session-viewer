"""The batch-position ring and its name tag on the Overview and Search map (D9 V1.1).

The tag is off by default and follows the Overlays "Name tags" row (1 Dec 2026):
close positions made the always-on tags hard to read.

Screen drawing only. The marker's position, its radius and its status colour
come from the builders and ``presentation.marker_palette``, as for every other
marker. The PDF still strokes a batch position as a circle of its image radius.

Both items ignore the view transform, so they keep one size on screen at every
zoom and never hide the camera frame. Their sizes are the Atlas leaf ring's
screen tokens (``services.atlas_marker_style``), not new numbers: the fill
radius of a leaf is the ring's centre line (about 8 px across with its stroke),
the leaf's status width is the ring's line and the leaf halo is its halo.
"""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QGraphicsItem

from tomography_session_browser.presentation.design_tokens import SANS_FONT_NAME
from tomography_session_browser.services.atlas_marker_style import (
    LABEL_CORNER_RADIUS_DP,
    LABEL_FONT_SIZE_DP,
    LABEL_HEIGHT_DP,
    LABEL_HORIZONTAL_PADDING_DP,
    LEAF_FILL_RADIUS_DP,
    LEAF_HALO_WIDTH_DP,
    LEAF_HIT_RADIUS_DP,
    LEAF_STATUS_WIDTH_DP,
    MARKER_INK,
    MARKER_LABEL_TEXT,
)

#: The ring's centre line, line width and halo width, in device-independent px.
RING_RADIUS_DP = LEAF_FILL_RADIUS_DP
RING_WIDTH_DP = LEAF_STATUS_WIDTH_DP
RING_HALO_WIDTH_DP = LEAF_HALO_WIDTH_DP
#: A selected ring draws a heavier line, as a selected marker outline does.
RING_SELECTED_WIDTH_DP = 2.0
#: Where the leader meets the tag, from the ring's centre: down and to the left,
#: so that the tag sits outside the camera frame at the default zoom (board 1 A).
TAG_ANCHOR_DP = QPointF(-26.0, 12.0)
#: The plate under the tag's text: the Atlas label plate (88 % ink).
TAG_PLATE_ALPHA = 0.88


class BatchRingItem(QGraphicsItem):
    """A hollow ring in the batch status colour with a thin dark halo. No cross, no fill."""

    def __init__(self, colour: QColor, *, selected: bool) -> None:
        super().__init__()
        self._colour = QColor(colour)
        self._width = RING_SELECTED_WIDTH_DP if selected else RING_WIDTH_DP
        # Wide enough for the hit circle: a scene looks up items by their bounds first.
        outer = max(LEAF_HIT_RADIUS_DP, RING_RADIUS_DP + RING_HALO_WIDTH_DP / 2.0) + 1.0
        self._bounds = QRectF(-outer, -outer, 2.0 * outer, 2.0 * outer)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations, True)

    @property
    def colour(self) -> QColor:
        return QColor(self._colour)

    @property
    def line_width(self) -> float:
        return self._width

    def boundingRect(self) -> QRectF:  # noqa: N802 - Qt signature
        return self._bounds

    def shape(self) -> QPainterPath:
        # Clicks find the ring across the Atlas leaf's hit circle, so the
        # small ring stays easy to hit at every zoom.
        path = QPainterPath()
        path.addEllipse(QPointF(0.0, 0.0), LEAF_HIT_RADIUS_DP, LEAF_HIT_RADIUS_DP)
        return path

    def paint(self, painter: QPainter, _option, _widget=None) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        halo = QPen(QColor(MARKER_INK), max(RING_HALO_WIDTH_DP, self._width + 1.4))
        painter.setPen(halo)
        painter.drawEllipse(QPointF(0.0, 0.0), RING_RADIUS_DP, RING_RADIUS_DP)
        painter.setPen(QPen(self._colour, self._width))
        painter.drawEllipse(QPointF(0.0, 0.0), RING_RADIUS_DP, RING_RADIUS_DP)


def tag_font() -> QFont:
    font = QFont(SANS_FONT_NAME)
    font.setPixelSize(round(LABEL_FONT_SIZE_DP))
    return font


class BatchTagItem(QGraphicsItem):
    """The batch name on an ink plate, with a short leader line to the ring. Only while the Name tags row is on."""

    def __init__(self, text: str, colour: QColor) -> None:
        super().__init__()
        self._text = text
        self._colour = QColor(colour)
        width = QFontMetricsF(tag_font()).horizontalAdvance(text) + 2.0 * LABEL_HORIZONTAL_PADDING_DP
        anchor = TAG_ANCHOR_DP
        self._plate = QRectF(anchor.x() - width, anchor.y() - LABEL_HEIGHT_DP / 2.0, width, LABEL_HEIGHT_DP)
        distance = math.hypot(anchor.x(), anchor.y())
        reach = RING_RADIUS_DP + RING_HALO_WIDTH_DP / 2.0
        self._leader_start = QPointF(anchor.x() / distance * reach, anchor.y() / distance * reach)
        self._leader_end = anchor
        self._bounds = self._plate.united(QRectF(self._leader_start, self._leader_end).normalized()).adjusted(
            -2.0, -2.0, 2.0, 2.0
        )
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations, True)

    @property
    def plate(self) -> QRectF:
        return QRectF(self._plate)

    @property
    def text(self) -> str:
        return self._text

    def boundingRect(self) -> QRectF:  # noqa: N802 - Qt signature
        return self._bounds

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        path.addRect(self._plate)
        return path

    def paint(self, painter: QPainter, _option, _widget=None) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        ink = QPen(QColor(MARKER_INK), 2.4)
        ink.setCapStyle(Qt.PenCapStyle.FlatCap)
        painter.setPen(ink)
        painter.drawLine(self._leader_start, self._leader_end)
        line = QPen(self._colour, 1.0)
        line.setCapStyle(Qt.PenCapStyle.FlatCap)
        painter.setPen(line)
        painter.drawLine(self._leader_start, self._leader_end)
        plate = QColor(MARKER_INK)
        plate.setAlphaF(TAG_PLATE_ALPHA)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(plate)
        painter.drawRoundedRect(self._plate, LABEL_CORNER_RADIUS_DP, LABEL_CORNER_RADIUS_DP)
        painter.setFont(tag_font())
        painter.setPen(QColor(MARKER_LABEL_TEXT))
        painter.drawText(self._plate, Qt.AlignmentFlag.AlignCenter, self._text)

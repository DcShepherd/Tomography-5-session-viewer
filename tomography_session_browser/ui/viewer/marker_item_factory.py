"""Scene items for the markers that are not Atlas glyphs.

Functions that build items and return them; they never add them to a scene
and never keep them. ``MarkerLayer.marker_items`` is the one owner: the
layer adds each returned item to its scene and registers it, in the order
given. Each item comes back with its marker (data 0), its role (data 1, if
it has one), its tooltip and its z-value.
"""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPen, QPolygonF
from PySide6.QtWidgets import (
    QAbstractGraphicsShapeItem,
    QGraphicsEllipseItem,
    QGraphicsItem,
    QGraphicsLineItem,
    QGraphicsPathItem,
    QGraphicsPolygonItem,
    QGraphicsRectItem,
    QGraphicsTextItem,
)

from tomography_session_browser.domain.markers import AtlasLodRole, ImageMarker, MarkerType
from tomography_session_browser.presentation.design_tokens import SANS_FONT_NAME
from tomography_session_browser.presentation.marker_palette import FRAME_HALO, MarkerShape, marker_shape
from tomography_session_browser.services.batch_label_service import LABEL_STROKE_WIDTH_PX, batch_label_screen_font_size_px
from tomography_session_browser.ui.theme import current_palette
from tomography_session_browser.ui.viewer.batch_ring import BatchRingItem, BatchTagItem
from tomography_session_browser.ui.viewer.constants import EXPOSURE_MARKER_HIGHLIGHT_WIDTH, NAME_TAGS
from tomography_session_browser.ui.viewer.marker_paint import (
    batch_label_color,
    batch_label_scene_origin,
    batch_label_text_path,
    exposure_highlight_color,
    marker_colors,
    marker_label_anchor,
    marker_outline,
)


@dataclass(frozen=True, slots=True)
class MarkerLook:
    """What the item builders read from the layer for one redraw."""

    #: Displayed scene units per reference pixel (``MarkerLayer.style_scene_units``).
    style_units: float
    #: The camera's screen pixels per scene unit.
    transform_scale: float
    #: The shown image, (height, width), or ``None``.
    image_shape: tuple[int, int] | None
    visible_types: frozenset[str]
    atlas_lod: bool
    exposure_highlights: frozenset[str]


def _tagged(item: QGraphicsItem, marker: ImageMarker, z: float, tooltip: str | None, role: str | None = None) -> QGraphicsItem:
    item.setZValue(z)
    item.setData(0, marker)
    if role is not None:
        item.setData(1, role)
    if tooltip is not None:  # A frame's halo has none.
        item.setToolTip(tooltip)
    return item


def _outline(marker: ImageMarker, radius: float, pen: QPen, *, box: QBrush, polygon: QBrush,
             point: QBrush) -> QAbstractGraphicsShapeItem | QGraphicsLineItem:
    """The marker's own geometry: its box, line, polygon or point circle."""

    item: QAbstractGraphicsShapeItem
    if marker.bbox is not None:
        x, y, width, height = marker.bbox
        item = QGraphicsRectItem(x, y, width, height)
        item.setBrush(box)
    elif marker.polygon and len(marker.polygon) == 2:
        start, end = marker.polygon
        line = QGraphicsLineItem(start[0], start[1], end[0], end[1])
        line.setPen(pen)
        return line
    elif marker.polygon:
        item = QGraphicsPolygonItem(QPolygonF([QPointF(x, y) for x, y in marker.polygon]))
        item.setBrush(polygon)
    else:
        assert marker.x is not None and marker.y is not None
        item = QGraphicsEllipseItem(marker.x - radius, marker.y - radius, radius * 2, radius * 2)
        item.setBrush(point)
    item.setPen(pen)
    return item


def marker_items(marker: ImageMarker, look: MarkerLook) -> list[QGraphicsItem]:
    """The items of one marker that is neither an Atlas glyph nor a batch label, in drawing order."""

    items: list[QGraphicsItem] = []
    radius = marker.radius or 8.0 * look.style_units
    point_shape = marker_shape(marker.marker_type)
    pen_color, fill_color = marker_colors(marker)
    tint = QBrush(QColor(fill_color.red(), fill_color.green(), fill_color.blue(), 35))
    pen = QPen(pen_color, 2.0 if marker.selected else 1.4)
    if marker.selected and marker.marker_type == MarkerType.EXPOSURE_AREA:
        # Over the highlight ring (4 px on screen) in its status colour: at a scene
        # width of 2 the line was a fraction of a pixel with a whole tile in view,
        # and the ring hid it.
        pen.setCosmetic(True)
    outline = marker_outline(marker)
    if outline.line == "dash":
        pen.setStyle(Qt.PenStyle.DashLine)
    elif outline.line == "dot":
        pen.setStyle(Qt.PenStyle.DotLine)
    # Markers approximated from MRC stage metadata get a
    # dashed stroke so the user can tell them apart from
    # recorded acquisitions. The PDF render does the same.
    if marker.metadata and marker.metadata.get("inferred_from_stage"):
        pen.setStyle(Qt.PenStyle.DashLine)
    brush = QBrush(fill_color)
    fill = tint
    if marker.bbox is not None:
        x, y, width, height = marker.bbox
        atlas_outline = look.atlas_lod and (
            marker.marker_type == MarkerType.OVERVIEW
            or marker.metadata.get("atlas_lod_role") in {AtlasLodRole.SEARCH_MAP_FOOTPRINT, AtlasLodRole.SEARCH_MAP_TILE}
        )
        if atlas_outline:
            pen.setCosmetic(True)
            pen.setWidthF(1.2)
            fill = QBrush(Qt.BrushStyle.NoBrush)
        elif marker.marker_type == MarkerType.CAMERA_FOV:
            pen.setCosmetic(True)
            fallback_fill = bool(marker.metadata.get("filled_fallback")) if marker.metadata else False
            fill = QBrush(fill_color if fallback_fill else Qt.BrushStyle.NoBrush)
        elif outline.halo:
            fill = QBrush(Qt.BrushStyle.NoBrush)
        if outline.halo and not marker.selected:
            # A dark halo under a neutral frame keeps it legible on a
            # bright image as well as a dark one.
            halo_pen = QPen(QColor(FRAME_HALO), pen.widthF() + 2.0)
            halo_pen.setCosmetic(pen.isCosmetic())
            halo_colour = halo_pen.color()
            halo_colour.setAlpha(150)
            halo_pen.setColor(halo_colour)
            halo = QGraphicsRectItem(x, y, width, height)
            halo.setPen(halo_pen)
            halo.setBrush(QBrush(Qt.BrushStyle.NoBrush))
            items.append(_tagged(halo, marker, 13.5 if marker.marker_type == MarkerType.CAMERA_FOV else 14.5, None, "halo"))
    elif point_shape is MarkerShape.RING and not marker.polygon:
        # The image-radius circle stays as the click target, drawn
        # clear: the ring and its tag below are what shows (D9 V1.1).
        pen, brush = QPen(Qt.PenStyle.NoPen), QBrush(Qt.BrushStyle.NoBrush)
    shape = _outline(marker, radius, pen, box=fill, polygon=tint, point=brush)
    if marker.marker_type in {MarkerType.EXPOSURE_AREA, MarkerType.CAMERA_FOV} and (
            marker.selected or marker.id in look.exposure_highlights):
        items.append(exposure_highlight_edge(marker, radius))
    z = 14 if marker.marker_type == MarkerType.CAMERA_FOV else (20 if marker.selected else 15)
    items.append(_tagged(shape, marker, z, marker.tooltip or marker.label or marker.marker_type))
    has_centre = marker.x is not None and marker.y is not None
    if point_shape is MarkerShape.CROSS and has_centre:
        items.extend(cross_marker(marker, radius, pen_color))
    if point_shape is MarkerShape.RING and has_centre and marker.bbox is None and not marker.polygon:
        items.extend(batch_ring(marker, pen_color, tag=NAME_TAGS in look.visible_types))
        return items
    if marker.marker_type == MarkerType.STAGE_CROSSHAIR and has_centre:
        # A larger axis-aligned crosshair so the stage origin reads
        # differently from a batch / tilt marker.
        items.extend(axis_crosshair(marker, radius * 2.4, pen_color))
    if marker.label:
        theme = current_palette()
        label = QGraphicsTextItem(marker.label)
        label.setFont(QFont(SANS_FONT_NAME, 9))
        units = look.style_units
        label.setScale(units)
        label.setDefaultTextColor(QColor(theme.text_strong))
        anchor = marker_label_anchor(marker)
        label.setPos(anchor.x() + radius + 4 * units, anchor.y() - radius - 2 * units)
        items.append(_tagged(label, marker, 21 if marker.selected else 16, marker.tooltip or marker.label, "label"))
    return items


def batch_label_items(marker: ImageMarker, look: MarkerLook) -> list[QGraphicsItem]:
    """A batch number at one size on screen: its shadow, halo and text; none if it cannot be placed."""

    if not marker.label or marker.x is None or marker.y is None or look.image_shape is None:
        return []
    scale = look.transform_scale
    displayed_height, displayed_width = look.image_shape
    font = QFont(SANS_FONT_NAME)
    font.setPixelSize(round(batch_label_screen_font_size_px(scale * look.style_units)))
    font.setWeight(QFont.Weight.Black)

    path = batch_label_text_path(marker.label, font)
    text_rect = path.boundingRect()
    if text_rect.isEmpty():
        return []
    x, y = batch_label_scene_origin(
        marker,
        label_size=(text_rect.width() / scale, text_rect.height() / scale),
        image_size=(displayed_width, displayed_height),
    )

    theme = current_palette()
    shadow_color = QColor(theme.overlay_label_shadow)
    shadow_color.setAlpha(105)
    halo_color = QColor(theme.overlay_label_halo)
    halo_color.setAlpha(178)
    halo_pen = QPen(halo_color, LABEL_STROKE_WIDTH_PX)
    halo_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    halo_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    layers = (
        (QPen(Qt.PenStyle.NoPen), QBrush(shadow_color), (x + 1.4 / scale, y + 1.4 / scale), 30),
        (halo_pen, QBrush(Qt.BrushStyle.NoBrush), (x, y), 31),
        (QPen(Qt.PenStyle.NoPen), QBrush(batch_label_color(set(look.visible_types))), (x, y), 32),
    )
    items: list[QGraphicsItem] = []
    for pen, brush, (left, top), z in layers:
        item = QGraphicsPathItem(path)
        item.setPen(pen)
        item.setBrush(brush)
        item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations, True)
        item.setPos(left, top)
        items.append(_tagged(item, marker, z, marker.tooltip or marker.label, "batch_label"))
    return items


def exposure_highlight_edge(marker: ImageMarker, radius: float) -> QGraphicsItem:
    pen = QPen(exposure_highlight_color(), EXPOSURE_MARKER_HIGHLIGHT_WIDTH)
    pen.setCosmetic(True)
    clear = QBrush(Qt.BrushStyle.NoBrush)
    edge = _outline(marker, radius, pen, box=clear, polygon=clear, point=clear)
    # Draw just below the exposure marker so the blue reads as a highlight edge
    # while the exposure's own status-coloured line and tint remain.
    return _tagged(edge, marker, 19, marker.tooltip or marker.label or marker.marker_type)


def batch_ring(marker: ImageMarker, colour: QColor, *, tag: bool) -> list[QGraphicsItem]:
    """The batch-position ring at one size on screen, and its name tag when ``tag`` (the Name tags row)."""

    assert marker.x is not None and marker.y is not None
    tooltip = marker.tooltip or marker.label or marker.marker_type
    items: list[QGraphicsItem] = [BatchRingItem(colour, selected=marker.selected)]
    if tag and marker.label:
        items.append(BatchTagItem(marker.label, colour))
    for z, (item, role) in enumerate(zip(items, ("ring", "tag"))):
        item.setPos(float(marker.x), float(marker.y))
        _tagged(item, marker, (22 if marker.selected else 17) - z, tooltip, role)
    return items


def cross_marker(marker: ImageMarker, radius: float, color: QColor) -> list[QGraphicsItem]:
    assert marker.x is not None and marker.y is not None
    pen = QPen(color, 2.0 if marker.selected else 1.5)
    x, y = marker.x, marker.y
    lines = [QGraphicsLineItem(x - radius, y - radius, x + radius, y + radius),
             QGraphicsLineItem(x - radius, y + radius, x + radius, y - radius)]
    for line in lines:
        line.setPen(pen)
        _tagged(line, marker, 22 if marker.selected else 17, marker.tooltip or marker.label or marker.marker_type)
    return list(lines)


def axis_crosshair(marker: ImageMarker, length: float, color: QColor) -> list[QGraphicsItem]:
    """An axis-aligned crosshair (vertical + horizontal) for a STAGE_CROSSHAIR marker."""

    assert marker.x is not None and marker.y is not None
    pen = QPen(color, 1.6)
    pen.setStyle(Qt.PenStyle.DashLine)
    x, y = marker.x, marker.y
    lines = [QGraphicsLineItem(x - length, y, x + length, y), QGraphicsLineItem(x, y - length, x, y + length)]
    for line in lines:
        line.setPen(pen)
        _tagged(line, marker, 18, marker.tooltip or marker.label or "Stage origin")
    return list(lines)

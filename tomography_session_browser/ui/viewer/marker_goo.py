"""Atlas batch markers that bud apart, or flow together, as the zoom regroups them.

When a zoom changes which batch positions the Atlas merges (``services/atlas_lod``),
the new glyphs would replace the old ones at once. Here a cluster that splits
buds its members off like droplets, each held to the parent by a bridge that
pinches and snaps, while the parent shrinks away. Zooming out runs the same in
reverse: positions flow into the cluster that now holds them. The regroup comes
in the frame the zoom crosses a merge (``AtlasRegroup``). The droplets keep
their place and speed, so a regroup that comes while one runs continues from
where everything is drawn (``goo_model``); a faster zoom gives shorter runs.

Display only. Every glyph of the groups at the current zoom is drawn where
``atlas_batch_view`` puts it: the droplets are painted by a widget floating over
the canvas (so an image export never contains them), and the real glyphs they
turn into only fade in as the droplets settle into them. The old glyphs fade
out over the first frames. Positions, clustering and counts are untouched.
With reduced motion or a hidden canvas nothing animates; past
:data:`GOO_MAX_DROPLETS` droplets at once, the groups farthest from the pointer
cross-fade instead. A tooltip, a hidden canvas or a hover on a glyph still
coming in ends the goo: every glyph then shows in full.
"""
from __future__ import annotations

from collections.abc import Callable, Hashable, Sequence
from dataclasses import dataclass
from functools import partial
import math

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QTransform
from PySide6.QtWidgets import QGraphicsItem, QGraphicsScene, QGraphicsView, QWidget
import shiboken6

from tomography_session_browser.domain.markers import BATCH_GLYPH_ROLES, ImageMarker, MarkerType
from tomography_session_browser.services.atlas_marker_style import LEAF_DIAMETER_DP, LEAF_HALO_WIDTH_DP, LEAF_RING_RADIUS_DP, MARKER_INK
from tomography_session_browser.ui.motion import (
    GOO_BRIDGE_REACH,
    GOO_BRIDGE_WAIST,
    GOO_BUDGET_FADE_MS,
    GOO_CROSSFADE_MS,
    GOO_FAST_SPEED,
    GOO_LAND_FAST_MS,
    GOO_LAND_MS,
    GOO_LEAD,
    GOO_LONGEST_MS,
    GOO_MAX_DROPLETS,
    GOO_REVEAL_FROM,
    GOO_SHORTEST_MS,
    GOO_SLOW_SPEED,
    GOO_STAGGER_MAX,
    GOO_STAGGER_MS,
    TICKER,
)
from tomography_session_browser.presentation.atlas_colouring import AtlasColouring
from tomography_session_browser.ui.viewer.goo_model import GooBlob, GooModel, GooParams, Point, bridge, smooth
from tomography_session_browser.ui.viewer.marker_paint import glyph_colour_key, key_colour

GOO_PARAMS = GooParams(
    shortest_ms=GOO_SHORTEST_MS,
    longest_ms=GOO_LONGEST_MS,
    slow_speed=GOO_SLOW_SPEED,
    fast_speed=GOO_FAST_SPEED,
    waist=GOO_BRIDGE_WAIST,
    reach=GOO_BRIDGE_REACH,
    reveal_from=GOO_REVEAL_FROM,
    crossfade_ms=GOO_CROSSFADE_MS,
    stagger_ms=GOO_STAGGER_MS,
    stagger_max=GOO_STAGGER_MAX,
    budget=GOO_MAX_DROPLETS,
    budget_fade_ms=GOO_BUDGET_FADE_MS,
    lead=GOO_LEAD,
    land_ms=GOO_LAND_MS,
    land_fast_ms=GOO_LAND_FAST_MS,
)

#: How far outside the viewport a regroup still moves, in pixels.
GOO_VIEW_MARGIN_PX = 24.0

#: Paint nothing fainter or smaller than this.
_FAINT = 0.01
_TINY_PX = 0.2

#: Droplet discs are drawn from small cached pictures, by radius in steps of
#: 1 / ``_SPRITE_STEPS`` px: an antialiased ring and disc cost about twice as much
#: drawn each frame. At most ``_SPRITE_LIMIT`` are kept.
_SPRITE_STEPS = 4
_SPRITE_LIMIT = 512
_SPRITES: dict[tuple[int, int, float, bool], QPixmap] = {}


@dataclass(frozen=True, slots=True)
class DropletFrame:
    """One droplet as a frame drew it, in viewport pixels (for read-outs and the bench)."""

    ident: int
    regroup: int
    splits: bool
    centre: Point
    #: Where this run started and where it lands.
    start: Point
    end: Point
    radius: float
    #: How opaque it was drawn (0 before a fading droplet opens).
    opacity: float
    #: Its bridge to the anchor held this frame (the discs touch, or the waist is 1 px or more).
    connected: bool
    #: The run has opened and not yet landed.
    moving: bool


# -- read-outs: what a goo did, for the bench (empty in the app) ---------------------------


@dataclass(frozen=True, slots=True)
class RegroupStarted:
    """The goo took on a regroup: the model's index for it, its droplets and its cross-faded groups."""

    chain: int
    index: int
    droplets: int
    faded: int


@dataclass(frozen=True, slots=True)
class ChainEnded:
    """A chain of regroups ended: it landed, or it was ended with droplets still moving (``cut_short``)."""

    chain: int
    cut_short: bool


@dataclass(frozen=True, slots=True)
class FramePainted:
    """The goo painted a frame: its droplets as drawn."""

    chain: int
    droplets: tuple[DropletFrame, ...]


GooEvent = RegroupStarted | ChainEnded | FramePainted
#: Called with each :data:`GooEvent` of a view's goo (``AtlasRegroup.watchers``).
GooWatcher = Callable[[GooEvent], None]


def tell(watchers: Sequence[GooWatcher], event: GooEvent) -> None:
    for watcher in watchers:
        watcher(event)


#: A group drawn at one moment: discs (centre, radius, colour, opacity) and bridges
#: (outline, colour at each end, each end's centre, opacity), in viewport pixels.
GooShapes = tuple[list[tuple[Point, float, QColor, float]], list[tuple[QPainterPath, QColor, QColor, Point, Point, float]]]


def blobs_from_markers(markers: Sequence[ImageMarker], colouring: AtlasColouring | None = None) -> list[GooBlob]:
    """The Atlas batch glyphs among ``markers``, as ``atlas_lod_display_markers`` built them.

    With a ``colouring`` a leaf takes its key and a cluster the neutral fill, as drawn.
    """

    blobs: list[GooBlob] = []
    for marker in markers:
        if marker.x is None or marker.y is None:
            continue
        if marker.marker_type == MarkerType.BATCH_CLUSTER:
            members = tuple(str(member) for member in marker.metadata.get("member_ids", ()))
        elif marker.metadata.get("atlas_lod_role") in BATCH_GLYPH_ROLES:
            members = (marker.id,)
        else:
            continue
        diameter = float(marker.metadata.get("diameter_px") or LEAF_DIAMETER_DP)
        radius = diameter / 2.0 if marker.marker_type == MarkerType.BATCH_CLUSTER else LEAF_RING_RADIUS_DP
        blobs.append(GooBlob(marker.id, members, float(marker.x), float(marker.y), radius,
                             glyph_colour_key(marker, colouring)))
    return blobs


def glyph_holds(marker: object, members: frozenset[str]) -> bool:
    """Whether ``marker`` is the Atlas batch glyph that holds every one of ``members``."""

    if not isinstance(marker, ImageMarker):
        return False
    if marker.marker_type == MarkerType.BATCH_CLUSTER:
        return members <= {str(member) for member in marker.metadata.get("member_ids", ())}
    return marker.metadata.get("atlas_lod_role") in BATCH_GLYPH_ROLES and members == {marker.id}


def items_by_key(items: Sequence[QGraphicsItem]) -> dict[str, list[QGraphicsItem]]:
    """The scene items of each batch glyph (its shape and its number label), by marker id."""

    out: dict[str, list[QGraphicsItem]] = {}
    for item in items:
        marker = item.data(0)
        if isinstance(marker, ImageMarker):
            out.setdefault(marker.id, []).append(item)
    return out


class MarkerGoo(QWidget):
    """The painter of the regroups now running, floating over the canvas: one for the life of a view.

    It draws the ``model`` its owner (``AtlasRegroup``) keeps, and holds no
    model state of its own. ``scene_to_view`` gives the view's scene-to-viewport
    transform; it is asked once a frame, so the droplets stay on the image when
    the view moves. The real glyphs of the current layout (``items``) are kept
    at the opacity the model gives them; old glyphs that fade out are held in
    the scene as ghosts that take no input. While a chain of regroups runs it
    is shown, on the shared ticker and filtering the viewport; idle, it is
    hidden and does none of these. Clicks pass through. ``ended`` hears when a
    chain ends (with whether droplets were still moving); ``painted``, the
    droplets of each frame drawn.
    """

    def __init__(
        self,
        parent: QWidget,
        scene: QGraphicsScene,
        scene_to_view: Callable[[], QTransform],
        model: GooModel,
        *,
        ended: Callable[[bool], None] | None = None,
        painted: Callable[[list[DropletFrame]], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("markerGoo")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()
        self.model = model
        self._ended = ended
        self._painted_frame = painted
        self._scene = scene
        self._scene_to_view = scene_to_view
        self._items: dict[str, list[QGraphicsItem]] = {}
        self._ghosts: dict[str, list[QGraphicsItem]] = {}
        self._dimmed: set[str] = set()
        self._colours: dict[Hashable, QColor] = {}
        self._shapes: tuple[float, QTransform, list[GooShapes]] | None = None
        self._painted: QRectF | None = None
        #: A chain of regroups is running: shown, on the ticker, filtering the viewport.
        self._running = False
        #: The droplets of the last frame worked out, for read-outs.
        self.frame_droplets: list[DropletFrame] = []
        self.destroyed.connect(partial(TICKER.remove, self))

    # -- the ticker's contract -------------------------------------------------------

    @property
    def is_animating(self) -> bool:
        return TICKER.contains(self)

    @property
    def settled(self) -> bool:
        return not self.model.busy

    @property
    def running(self) -> bool:
        return self._running

    def step(self, dt: float) -> None:
        self.model.step(dt)
        self._refresh()

    def notify_settled(self) -> None:
        self._finish()

    # -- regroups --------------------------------------------------------------------

    def take(
        self,
        ghosts: set[str],
        new_items: dict[str, list[QGraphicsItem]],
        old_items: dict[str, list[QGraphicsItem]],
    ) -> None:
        """The model has just regrouped: ``new_items`` are the glyphs drawn for it, ``old_items`` those taken away.

        ``ghosts`` are the old glyphs the model fades out. A full redraw passes
        every glyph; a live regroup only those that changed. Starts a chain if
        none runs, and ends it at once if the model is not busy.
        """

        if not self._running:
            self._start()
        for items in self._ghosts.values():
            for item in items:
                if shiboken6.isValid(item) and item.scene() is None:
                    self._scene.addItem(item)  # lifted off for a new level (``carry``)
        for key in ghosts:
            self._drop_ghost(key)
            held = [item for item in old_items.get(key, ()) if shiboken6.isValid(item)]
            for item in held:
                if item.scene() is None:
                    self._scene.addItem(item)
                demote_to_ghost(item)
            if held:
                self._ghosts[key] = held
        for key in old_items:
            self._items.pop(key, None)
        self._items.update({key: list(items) for key, items in new_items.items()})
        self._dimmed = set(self._items)
        self._shapes = None  # the model changed at the same time and place
        if self.model.busy:
            TICKER.add(self)
            self.raise_()
            self._refresh()
        else:
            self._finish()

    def lift(self) -> None:
        """A new level of the same image replaces the scene: take the ghosts off it first.

        The glyphs of the current layout go with the scene; the next redraw
        hands the new ones over.
        """

        for items in self._ghosts.values():
            for item in items:
                if shiboken6.isValid(item) and item.scene() is not None:
                    item.scene().removeItem(item)
        self._items = {}
        self._dimmed = set()

    def carry(self, ratio: float) -> None:
        """Go on over the new level: its scene units are the old ones times ``ratio`` (the owner rescales the model)."""

        for items in self._ghosts.values():
            for item in items:
                if shiboken6.isValid(item):
                    item.setPos(item.pos() * ratio)
        self._shapes = None

    def members_at(self, point: QPointF) -> frozenset[str] | None:
        """The members of the moving droplet drawn under ``point`` (viewport pixels), if any."""

        best: tuple[float, frozenset[str]] | None = None
        transform = self._scene_to_view()
        now = self.model.now
        for drop in self.model.drops:
            if now < drop.t0:
                continue
            x, y = drop.pos(now)
            centre = transform.map(QPointF(x, y))
            distance = math.hypot(centre.x() - point.x(), centre.y() - point.y())
            if distance <= drop.radius(now) + 2.0 and (best is None or distance < best[0]):
                best = (distance, drop.members)
        return None if best is None else best[1]

    def _hidden_at(self, point: QPointF) -> bool:
        """Whether a glyph still coming in is under ``point``: it must not show a hover part way in.

        One not in at all cannot be hit (Qt hit-tests nothing at opacity 0).
        """

        parent = self.parentWidget()
        view = parent.parentWidget() if parent is not None else None
        if not isinstance(view, QGraphicsView):
            return False
        coming = {id(item) for key in self._dimmed for item in self._items.get(key, ())}
        return any(id(item) in coming for item in view.items(point.toPoint()))

    def _drop_ghost(self, key: str) -> None:
        for item in self._ghosts.pop(key, ()):
            if shiboken6.isValid(item) and item.scene() is not None:
                item.scene().removeItem(item)

    def _apply_opacity(self) -> None:
        opacities = self.model.glyph_opacity()
        for key in self._dimmed | set(opacities):
            opacity = opacities.get(key, 1.0)
            for item in self._items.get(key, ()):
                if shiboken6.isValid(item):
                    item.setOpacity(opacity)
        self._dimmed = {key for key, value in opacities.items() if value < 1.0}
        faded = self.model.ghost_opacity()
        for key in list(self._ghosts):
            opacity = faded.get(key)
            if opacity is None:
                self._drop_ghost(key)
                continue
            for item in self._ghosts[key]:
                if shiboken6.isValid(item):
                    item.setOpacity(opacity)

    def _refresh(self) -> None:
        self._apply_opacity()
        rect = self._dirty_rect()
        dirty = rect if self._painted is None else rect.united(self._painted)
        self._painted = rect
        if not dirty.isEmpty():
            self.update(dirty.toAlignedRect())

    # -- drawing ---------------------------------------------------------------------

    def _colour(self, status: Hashable) -> QColor:
        colour = self._colours.get(status)
        if colour is None:
            colour = self._colours[status] = key_colour(status)
        return colour

    def shapes(self) -> list[GooShapes]:
        """Each group now, in viewport pixels: worked out once a frame for the paint and its region."""

        model = self.model
        transform = self._scene_to_view()
        if self._shapes is not None and self._shapes[0] == model.now and self._shapes[1] == transform:
            return self._shapes[2]
        m11, m12, m21, m22 = transform.m11(), transform.m12(), transform.m21(), transform.m22()
        dx, dy = transform.dx(), transform.dy()

        def to_view(point: Point) -> Point:
            return m11 * point[0] + m21 * point[1] + dx, m12 * point[0] + m22 * point[1] + dy

        params = model.params
        now = model.now
        by_anchor: dict[int, list] = {}
        for drop in model.drops:
            by_anchor.setdefault(id(drop.anchor), []).append(drop)
        frames: list[DropletFrame] = []
        result: list[GooShapes] = []
        for anchor in model.anchors:
            anchor_centre = to_view(anchor.pos)
            anchor_radius = anchor.radius(now)
            anchor_alpha = model.anchor_alpha(anchor)
            anchor_colour = self._colour(anchor.status)
            discs: list[tuple[Point, float, QColor, float]] = []
            bridges: list[tuple[QPainterPath, QColor, QColor, Point, Point, float]] = []
            for drop in by_anchor.get(id(anchor), ()):
                centre = to_view(drop.pos(now))
                radius = drop.radius(now)
                drop_progress = drop.progress(now)
                opened = now >= drop.t0
                alpha = model.droplet_alpha(drop)
                colour = self._colour(drop.status)
                neck = bridge(anchor_centre, anchor_radius, centre, radius, params) if anchor_alpha > 0.02 and alpha > 0.02 else None
                if neck is not None and neck.points:
                    bridges.append((bridge_path(neck.points), anchor_colour, colour, anchor_centre, centre, min(anchor_alpha, alpha)))
                if alpha > _FAINT and radius > _TINY_PX:
                    discs.append((centre, radius, colour, alpha))
                frames.append(DropletFrame(
                    drop.ident, drop.regroup, anchor.splits, centre, to_view(drop.p0), to_view(drop.p1), radius,
                    alpha if radius > _TINY_PX else 0.0, neck is not None and neck.connected,
                    opened and drop_progress < 1.0,
                ))
            if anchor_alpha > _FAINT and anchor_radius > _TINY_PX:
                discs.append((anchor_centre, anchor_radius, anchor_colour, anchor_alpha))
            result.append((discs, bridges))
        self.frame_droplets = frames
        self._shapes = (now, QTransform(transform), result)
        return result

    def _dirty_rect(self) -> QRectF:
        """What this frame paints, from the discs alone: a bridge lies between its two discs.

        Cheaper than :meth:`shapes`, which only the paint then works out (once).
        """

        model = self.model
        if not model.anchors:
            return QRectF()
        transform = self._scene_to_view()
        now = model.now
        left = top = math.inf
        right = bottom = -math.inf
        discs = [(anchor.pos, anchor.radius(now)) for anchor in model.anchors]
        discs += [(drop.pos(now), drop.radius(now)) for drop in model.drops]
        for (sx, sy), radius in discs:
            x = transform.m11() * sx + transform.m21() * sy + transform.dx()
            y = transform.m12() * sx + transform.m22() * sy + transform.dy()
            reach = radius + LEAF_HALO_WIDTH_DP + 4.0
            left, top = min(left, x - reach), min(top, y - reach)
            right, bottom = max(right, x + reach), max(bottom, y + reach)
        return QRectF(left, top, right - left, bottom - top)

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt API
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        ink = QColor(MARKER_INK)
        ratio = self.devicePixelRatioF()
        for discs, bridges in self.shapes():
            # The ink halo round each droplet first, as round each glyph; the
            # bridges then fill over it where they join. A bridge has no halo
            # of its own: thinning, it would turn into a dark thread.
            for (x, y), radius, _colour, alpha in discs:
                draw_sprite(painter, disc_sprite(ink, radius, ratio, halo=True), x, y, alpha)
            painter.setOpacity(1.0)
            painter.setPen(Qt.PenStyle.NoPen)
            for path, start_colour, end_colour, start, end, alpha in bridges:
                if start_colour == end_colour:
                    painter.setBrush(with_alpha(start_colour, alpha))
                else:
                    gradient = QLinearGradient(QPointF(*start), QPointF(*end))
                    gradient.setColorAt(0.0, with_alpha(start_colour, alpha))
                    gradient.setColorAt(1.0, with_alpha(end_colour, alpha))
                    painter.setBrush(gradient)
                painter.drawPath(path)
            for (x, y), radius, colour, alpha in discs:
                draw_sprite(painter, disc_sprite(colour, radius, ratio, halo=False), x, y, alpha)
            painter.setOpacity(1.0)
        if self._painted_frame is not None:
            self._painted_frame(self.frame_droplets)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 - Qt API
        if watched is not self.parentWidget():
            return False
        kind = event.type()
        if kind == QEvent.Type.Resize:
            self.setGeometry(watched.rect())
        elif kind in {QEvent.Type.Hide, QEvent.Type.ToolTip}:
            # A tooltip names the glyph under the pointer: every glyph shows in full first.
            self.dismiss()
        elif (kind == QEvent.Type.MouseMove and event.buttons() == Qt.MouseButton.NoButton
              and self._hidden_at(event.position())):
            self.dismiss()
        return False

    def moveEvent(self, event) -> None:  # noqa: N802 - Qt API
        # A scrolling view moves its viewport's children with the picture. The
        # droplets are placed by the view transform each frame, so the goo
        # stays on the viewport; moved, it would draw them out of place.
        super().moveEvent(event)
        if not self.pos().isNull():
            self.move(0, 0)

    # -- ending ------------------------------------------------------------------------

    def dismiss(self) -> None:
        """End now: the real glyphs show in full, and the old ones are gone."""

        TICKER.remove(self)
        self._finish()

    def _start(self) -> None:
        self._running = True
        parent = self.parentWidget()
        if parent is not None:
            self.setGeometry(parent.rect())
            parent.installEventFilter(self)
        self.show()
        self.raise_()

    def _finish(self) -> None:
        """The chain ends: every glyph in full, the old ones gone, the model at rest; then idle."""

        if not self._running:
            return
        self._running = False
        cut_short = self.model.busy
        if self._ended is not None:
            self._ended(cut_short)
        TICKER.remove(self)
        for key in list(self._ghosts):
            # A cleared scene deletes its items, so the image ends the goo
            # before it clears the scene.
            self._drop_ghost(key)
        # Only the glyphs still coming in: a number fading in at rest (``LabelFade``) goes on.
        for key in self._dimmed:
            for item in self._items.get(key, ()):
                if shiboken6.isValid(item):
                    item.setOpacity(1.0)
        self._items = {}
        self._dimmed = set()
        self.model.settle(self.model.blobs.values())
        parent = self.parentWidget()
        if parent is not None:
            parent.removeEventFilter(self)
        self.hide()
        # What the next chain starts from, as a new widget once did: a theme may change in between.
        self._colours = {}
        self._shapes = None
        self._painted = None
        self.frame_droplets = []


def disc_sprite(colour: QColor, radius: float, ratio: float, *, halo: bool) -> QPixmap:
    """A droplet's ink halo (``halo``) or its fill, centred in a small transparent picture."""

    steps = max(0, round(radius * _SPRITE_STEPS))
    key = (colour.rgba(), steps, ratio, halo)
    sprite = _SPRITES.get(key)
    if sprite is not None:
        return sprite
    if len(_SPRITES) >= _SPRITE_LIMIT:
        _SPRITES.clear()
    drawn = steps / _SPRITE_STEPS
    side = int(math.ceil((drawn + LEAF_HALO_WIDTH_DP + 2.0) * 2.0 * ratio)) + 2
    sprite = QPixmap(side, side)
    sprite.setDevicePixelRatio(ratio)
    sprite.fill(Qt.GlobalColor.transparent)
    painter = QPainter(sprite)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    if halo:
        painter.setPen(QPen(colour, LEAF_HALO_WIDTH_DP))
        painter.setBrush(Qt.BrushStyle.NoBrush)
    else:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(colour)
    centre = side / ratio / 2.0
    painter.drawEllipse(QPointF(centre, centre), drawn, drawn)
    painter.end()
    _SPRITES[key] = sprite
    return sprite


def draw_sprite(painter: QPainter, sprite: QPixmap, x: float, y: float, alpha: float) -> None:
    half = sprite.width() / sprite.devicePixelRatio() / 2.0
    painter.setOpacity(alpha)
    painter.drawPixmap(QPointF(x - half, y - half), sprite)


def with_alpha(colour: QColor, alpha: float) -> QColor:
    out = QColor(colour)
    out.setAlphaF(max(0.0, min(1.0, alpha)) * colour.alphaF())
    return out


def bridge_path(points: Sequence[Point]) -> QPainterPath:
    p1a, k1a, wa, k2a, p2a, p2b, k2b, wb, k1b, p1b = (QPointF(*point) for point in points)
    path = QPainterPath(p1a)
    path.quadTo(k1a, wa)
    path.quadTo(k2a, p2a)
    path.lineTo(p2b)
    path.quadTo(k2b, wb)
    path.quadTo(k1b, p1b)
    path.closeSubpath()
    return path


def view_area(view: QGraphicsView) -> Callable[[Point], bool]:
    """Whether a scene point is in ``view``'s viewport, give or take the margin."""

    transform = view.viewportTransform()
    area = QRectF(view.viewport().rect()).adjusted(-GOO_VIEW_MARGIN_PX, -GOO_VIEW_MARGIN_PX, GOO_VIEW_MARGIN_PX, GOO_VIEW_MARGIN_PX)
    return lambda point: area.contains(transform.map(QPointF(*point)))


def demote_to_ghost(item: QGraphicsItem) -> None:
    """An old item held in the scene as it fades out is only paint: nothing under the pointer may act on it."""

    item.setData(0, None)
    item.setToolTip("")
    item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
    item.setAcceptHoverEvents(False)


class LabelFade:
    """Number labels that change at rest fade: the new ones in, the old ones out (as ghosts).

    Display only, on the shared ticker. ``finish`` shows the new ones in full
    and removes the old ones; the scene must not be cleared before it.
    """

    def __init__(self, coming: Sequence[QGraphicsItem], going: Sequence[QGraphicsItem], scene: QGraphicsScene,
                 duration_ms: float = GOO_CROSSFADE_MS) -> None:
        self._coming = list(coming)
        self._going = list(going)
        self._duration = max(1e-3, duration_ms / 1000.0)
        self._elapsed = 0.0
        for item in self._going:
            if item.scene() is None:
                scene.addItem(item)
            demote_to_ghost(item)
        self._apply()
        TICKER.add(self)

    @property
    def settled(self) -> bool:
        return self._elapsed >= self._duration

    @property
    def is_animating(self) -> bool:
        return TICKER.contains(self)

    def step(self, dt: float) -> None:
        self._elapsed += max(0.0, dt)
        self._apply()

    def notify_settled(self) -> None:
        self.finish()

    def _apply(self) -> None:
        share = smooth(self._elapsed / self._duration)
        for item in self._coming:
            if shiboken6.isValid(item):
                item.setOpacity(share)
        for item in self._going:
            if shiboken6.isValid(item):
                item.setOpacity(1.0 - share)

    def finish(self) -> None:
        TICKER.remove(self)
        for item in self._coming:
            if shiboken6.isValid(item):
                item.setOpacity(1.0)
        for item in self._going:
            if shiboken6.isValid(item) and item.scene() is not None:
                item.scene().removeItem(item)
        self._coming, self._going = [], []


__all__ = [
    "GOO_PARAMS",
    "ChainEnded",
    "DropletFrame",
    "FramePainted",
    "GooBlob",
    "GooEvent",
    "GooWatcher",
    "LabelFade",
    "MarkerGoo",
    "RegroupStarted",
    "blobs_from_markers",
    "bridge_path",
    "demote_to_ghost",
    "glyph_holds",
    "items_by_key",
    "tell",
    "view_area",
]

"""The Atlas regroup's motion: one owner for the droplets of the batch glyphs as a zoom regroups them.

The marker layer keeps the scene items and decides which glyphs a regroup
replaces; this part keeps what moves: one :class:`GooModel` for the life of the
view (the glyphs last drawn and the droplets now running), the
:class:`MarkerGoo` overlay that paints it, the zoom's speed, the lead near a
motion's end, the number labels that fade at rest, and a regroup lifted off the
scene while a new level of the same image comes in. A regroup ends by setting
the model at rest; nothing is deleted. The camera only supplies where its
motion stops (``camera_motion.camera_end``). Display only.
"""
from __future__ import annotations

from collections.abc import Sequence
import math
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QGraphicsItem
import shiboken6

from tomography_session_browser.domain.markers import ImageMarker
from tomography_session_browser.ui.viewer.atlas_glyphs import GlyphBasis, GroupCut
from tomography_session_browser.ui.viewer.camera_motion import camera_end
from tomography_session_browser.ui.motion import motion_enabled
from tomography_session_browser.ui.viewer.goo_model import GooBlob, GooModel, Lead, ZoomSpeed
from tomography_session_browser.ui.viewer.marker_goo import (
    GOO_PARAMS,
    ChainEnded,
    DropletFrame,
    FramePainted,
    GooWatcher,
    LabelFade,
    MarkerGoo,
    RegroupStarted,
    items_by_key,
    tell,
    view_area,
)

if TYPE_CHECKING:
    from tomography_session_browser.ui.viewer.preview_camera import PreviewCamera
    from tomography_session_browser.ui.viewer.preview_image import PreviewImage
    from tomography_session_browser.ui.viewer.preview_view import ImagePreviewView

#: What the glyphs were drawn from apart from the zoom, and their groups. Their blobs are the model's.
Layout = tuple[GlyphBasis, GroupCut | None]


class AtlasRegroup:
    """The droplets of the Atlas batch glyphs over one ImagePreviewView."""

    def __init__(self, view: ImagePreviewView, *, image: PreviewImage, camera: PreviewCamera) -> None:
        self.view = view
        self.image = image
        self.camera = camera
        #: The glyphs last drawn (``blobs``) and the runs that move them, for the life of the view.
        self.model = GooModel(GOO_PARAMS)
        #: Paints the model over the viewport; made on the first regroup that moves.
        self.overlay: MarkerGoo | None = None
        #: What the batch glyphs were last drawn from, for the next regroup.
        self.layout: Layout | None = None
        #: How fast the zoom has moved so far: it sets how long a regroup's droplets run.
        self.zoom_speed = ZoomSpeed()
        #: Opens a regroup near the end of a zoom when the rest of the travel is done.
        self.lead = Lead(GOO_PARAMS.lead)
        #: Number labels that changed at rest, fading.
        self.label_fade: LabelFade | None = None
        #: The running regroup is lifted off the scene while a new level of the image comes in.
        self.lifted = False
        #: Read-outs of what the goo does (the bench); empty in the app.
        self.watchers: list[GooWatcher] = []
        #: Names each chain of regroups in the watchers' events: goes up when a model at rest starts to move.
        self.chain = 0

    # -- the camera ----------------------------------------------------------------------

    def sample(self, now: float) -> None:
        self.zoom_speed.sample(now, self.camera.transform_scale())

    def cut_scale(self) -> float:
        """The scale to cut the groups at now: the camera's, or its motion's end once that is nearly reached."""

        scale = self.camera.transform_scale()
        end = camera_end(self.camera, self.zoom_speed.start)
        return math.exp(self.lead.cut(math.log(scale), end[0] if end is not None else None))

    def finish_in(self) -> float | None:
        end = camera_end(self.camera, self.zoom_speed.start)
        return end[1]() if end is not None else None

    def may_move(self) -> bool:
        return motion_enabled(self.view) and self.view.isVisible()

    # -- regroups ------------------------------------------------------------------------

    @property
    def busy(self) -> bool:
        """A regroup is moving now."""

        return self.model.busy

    def regroup(self, layout: Layout, blobs: Sequence[GooBlob], new_items: Sequence[QGraphicsItem],
                old_items: Sequence[QGraphicsItem], *, animate: bool = True) -> None:
        """Move from the last layout to ``layout`` and its ``blobs``: ``new_items`` were drawn for it, ``old_items`` taken away.

        A regroup still running continues from where it is drawn, also over a
        new level of the same image (``lift``). Anything else drawn from, or
        ``animate`` off, changes the glyphs at once.
        """

        basis, groups = layout
        previous = self.layout
        self.layout = layout
        lifted, self.lifted = self.lifted, False
        same = previous is not None and (previous[0] == basis or (lifted and previous[0].same_image(basis)))
        if previous is None or not same or not animate:
            self.dismiss()
            self.model.settle(blobs)
            return
        moving = self.model.busy
        if not moving and (previous[1] == groups or not self.may_move()):
            # Nothing to move from, or no motion: the glyphs change at once.
            self.model.settle(blobs)
            return
        new_by_key, old_by_key = items_by_key(new_items), items_by_key(old_items)
        speed, pointer, finish_in = self.zoom_speed.peak, self.pointer_in_scene(), self.finish_in()
        if not moving:
            self.chain += 1
        result = self.model.regroup(blobs, speed, visible=view_area(self.view), pointer=pointer, finish_in=finish_in)
        record = result.record
        if record is not None and self.watchers:
            tell(self.watchers, RegroupStarted(self.chain, record.index, record.droplets, record.faded))
        self.painter().take(result.ghosts, new_by_key, old_by_key)

    def painter(self) -> MarkerGoo:
        """The one overlay of this view, made the first time a regroup moves."""

        if self.overlay is None:
            self.overlay = MarkerGoo(self.view.viewport(), self.image.scene, self.view.viewportTransform, self.model,
                                     ended=self._chain_ended, painted=self._frame_painted)
        return self.overlay

    def _chain_ended(self, cut_short: bool) -> None:
        if self.watchers:
            tell(self.watchers, ChainEnded(self.chain, cut_short=cut_short))

    def _frame_painted(self, droplets: list[DropletFrame]) -> None:
        if self.watchers:
            tell(self.watchers, FramePainted(self.chain, tuple(droplets)))

    def forget(self) -> None:
        """No layout to move from: the next draw changes the glyphs at once."""

        self.layout = None
        self.dismiss()
        self.model.settle(())

    def pointer_in_scene(self) -> tuple[float, float]:
        """The scene point under the pointer, or at the viewport's centre when the pointer is elsewhere."""

        viewport = self.view.viewport()
        at = viewport.mapFromGlobal(QCursor.pos())
        if not viewport.rect().contains(at):
            at = viewport.rect().center()
        point = self.view.mapToScene(at)
        return point.x(), point.y()

    def members_at(self, point: QPointF) -> frozenset[str] | None:
        """The members of the moving droplet drawn under ``point`` (viewport pixels), if a regroup runs."""

        overlay = self.overlay
        return overlay.members_at(point) if overlay is not None and self.busy else None

    def dismiss(self) -> None:
        """End a running regroup now, with every glyph showing in full."""

        self.lifted = False
        overlay = self.overlay
        if overlay is not None and overlay.running:
            overlay.dismiss()
        self.end_label_fade()

    # -- a new level of the same image ---------------------------------------------------

    def lift(self) -> bool:
        """A new level of the same image is replacing the scene: keep a running regroup for it.

        Returns whether one was kept; the next full redraw hands it the new glyphs.
        """

        self.end_label_fade()
        overlay = self.overlay
        if overlay is None or not self.busy:
            self.dismiss()
            return False
        overlay.lift()
        self.lifted = True
        return True

    def new_scene(self, level_ratio: float | None) -> None:
        """The scene was cleared. ``level_ratio``: a new level of the same image, scene units times it."""

        if level_ratio is None or level_ratio <= 0.0:
            # A new image is another scale: its first step is no zoom speed.
            self.zoom_speed.reset()
            return
        self.zoom_speed.shift(-math.log(level_ratio))
        self.model.rescale(level_ratio)
        if self.lifted and self.busy and self.overlay is not None:
            self.overlay.carry(level_ratio)

    # -- number labels -------------------------------------------------------------------

    def fade_labels(self, removed: Sequence[QGraphicsItem], added: Sequence[QGraphicsItem]) -> None:
        """At rest, the numbers that changed fade in (and the old ones out) instead of cutting."""

        if not self.may_move():
            return

        def labels(items: Sequence[QGraphicsItem]) -> dict[tuple[str, object], QGraphicsItem]:
            out = {}
            for item in items:
                marker = item.data(0)
                if item.data(1) == "atlas_batch_label" and isinstance(marker, ImageMarker):
                    out[(marker.id, marker.metadata.get("atlas_label_placement"))] = item
            return out

        before, after = labels(removed), labels(added)
        # The number of a glyph still coming in comes in with it.
        revealing = set(self.model.glyph_opacity()) if self.busy else set()
        coming = [item for key, item in after.items() if key not in before and key[0] not in revealing]
        going = [item for key, item in before.items()
                 if key not in after and shiboken6.isValid(item) and item.scene() is None]
        if coming or going:
            self.label_fade = LabelFade(coming, going, self.image.scene)

    def end_label_fade(self) -> None:
        fade, self.label_fade = self.label_fade, None
        if fade is not None:
            fade.finish()


__all__ = ["AtlasRegroup", "Layout"]

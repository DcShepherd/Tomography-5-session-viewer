"""Marker layer for the image viewer."""
from __future__ import annotations
from collections.abc import Callable
from dataclasses import replace
import time
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QAbstractGraphicsShapeItem, QGraphicsItem, QGraphicsLineItem
from tomography_session_browser.domain.markers import BATCH_GLYPH_ROLES, ImageMarker, MarkerType, is_batch_glyph
from tomography_session_browser.services.markers.shapes import project_marker_to_size
from tomography_session_browser.services.marker_clustering import ZOOM_DEBOUNCE_MS, MergeTree
from tomography_session_browser.presentation.atlas_colouring import AtlasColouring
from tomography_session_browser.ui.viewer.atlas_lod_items import AtlasLodMarkerItem
from tomography_session_browser.ui.viewer.constants import ATLAS_HIGHLIGHT_DIM_OPACITY, ATLAS_LOD_CLUSTER, ATLAS_LOD_DEFAULTS, DEFAULT_VISIBLE_MARKER_TYPES, HIGH_DETAIL_SCALE, MEDIUM_DETAIL_SCALE
from tomography_session_browser.ui.viewer.atlas_glyphs import GlyphBasis, GroupCut, atlas_display_markers, atlas_glyph_items, glyph_members, groups_at
from tomography_session_browser.ui.viewer.camera_motion import active_motions
from tomography_session_browser.ui.viewer.atlas_regroup import AtlasRegroup
from tomography_session_browser.ui.viewer.marker_item_factory import MarkerLook, batch_label_items, marker_items
from tomography_session_browser.ui.viewer.marker_goo import blobs_from_markers, items_by_key
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from tomography_session_browser.ui.viewer.overlay_preferences import MarkerFrame
    from tomography_session_browser.ui.viewer.preview_camera import PreviewCamera
    from tomography_session_browser.ui.viewer.preview_image import PreviewImage
    from tomography_session_browser.ui.viewer.preview_interaction import PreviewInteraction
    from tomography_session_browser.ui.viewer.preview_view import ImagePreviewView


class MarkerLayer:
    """The markers drawn over one ImagePreviewView's image.

    Draws into ``image``'s scene at ``camera``'s zoom, and keeps the keyboard
    cursor and exposure highlights ``interaction`` holds.
    """

    def __init__(
        self,
        view: ImagePreviewView,
        *,
        image: PreviewImage,
        camera: PreviewCamera,
        interaction: PreviewInteraction,
    ) -> None:
        self.view = view
        self.image = image
        self.camera = camera
        self.interaction = interaction
        self.source_markers: list[ImageMarker] = []
        self.marker_items: list[QGraphicsItem] = []
        self.visible_marker_types: set[str] = set(DEFAULT_VISIBLE_MARKER_TYPES)
        self.atlas_lod_enabled = False
        self.atlas_lod_options = dict(ATLAS_LOD_DEFAULTS)
        #: The nested grouping of each marker set, by fingerprint.
        self.merge_trees: dict[str, MergeTree] = {}
        self.last_display_markers: list[ImageMarker] = []
        self.marker_redraw_debounce = QTimer(view)
        self.marker_redraw_debounce.setSingleShot(True)
        self.marker_redraw_debounce.setInterval(ZOOM_DEBOUNCE_MS)
        self.marker_redraw_debounce.timeout.connect(self.redraw_at_rest)
        self.input_markers: list[ImageMarker] | None = None
        self.intrinsic_selection: frozenset[str] = frozenset()
        #: The colouring of the last frame (batch 4); ``None`` draws status colours.
        self.colouring: AtlasColouring | None = None
        #: The selection the last frame asked for, kept when a frame has no item.
        self.last_frame_selected_id: str | None = None
        #: The droplets of the Atlas batch glyphs as a zoom regroups them.
        self.motion = AtlasRegroup(view, image=image, camera=camera)
        #: The merge tree and its cut the batch glyphs were last drawn at.
        self.drawn_tree: MergeTree | None = None
        self.drawn_groups: GroupCut | None = None
        #: Go up with each new marker list and each new colouring (``goo_basis``).
        self.marker_generation = 0
        self.colouring_generation = 0
        #: The marker ids a colour key entry points at (batch 5); ``None`` shows every glyph in full.
        self.highlight: frozenset[str] | None = None
        #: Goes up when a drawn Atlas glyph may no longer match its marker (``invalidate_items``).
        self.item_generation = 0
        #: The generation the listed Atlas glyphs were drawn at; a full redraw keeps them only at the same one.
        self.drawn_generation = 0

    def invalidate_items(self) -> None:
        """The next full redraw builds every Atlas glyph again: the markers, their look or the theme changed."""

        self.item_generation += 1

    def set_highlight(self, ids: frozenset[str] | None) -> None:
        """Dim the Atlas batch glyphs outside ``ids``; ``None`` shows them all in full.

        Display only: the colouring, the clusters and the selection do not
        change, and nothing is redrawn. A cluster with a member in ``ids``
        stays bright. A new colouring or a new marker list clears it.
        """

        if ids == self.highlight:
            return
        self.highlight = ids
        if ids is not None:
            # A regroup fades glyphs in by their opacity: end it before dimming.
            self.motion.dismiss()
        self.apply_highlight()

    def apply_highlight(self) -> None:
        ids = self.highlight
        for item in self.marker_items:
            marker = item.data(0)
            if not isinstance(marker, ImageMarker) or not (
                isinstance(item, AtlasLodMarkerItem) or item.data(1) == "atlas_batch_label"
            ):
                continue
            lit = ids is None or marker.id in ids or (
                marker.marker_type == MarkerType.BATCH_CLUSTER
                and any(member in ids for member in marker.metadata.get("member_ids", ()))
            )
            item.setOpacity(1.0 if lit else ATLAS_HIGHLIGHT_DIM_OPACITY)

    def set_atlas_lod_enabled(self, enabled: bool) -> None:
        self.atlas_lod_enabled = bool(enabled)
        self.invalidate_items()
        self.merge_trees.clear()
        self.redraw_markers()

    def apply(self, frame: MarkerFrame) -> None:
        """Draw ``frame``: its markers, visible types, Atlas options and selection.

        The one way markers reach the layer (``TabSelection.publish``). It
        compares the frame with what it drew last: the same markers and the
        same look only reselect; anything else redraws once.
        """

        self.last_frame_selected_id = frame.selected_id
        lod = {key: key in frame.lod for key in ATLAS_LOD_DEFAULTS}
        look_changed = (
            set(frame.effective_types) != self.visible_marker_types
            or lod != self.atlas_lod_options
            or frame.colouring is not self.colouring
        )
        if look_changed:
            self.invalidate_items()
            if not frame.effective_types.issuperset(self.visible_marker_types):
                self.interaction.close_cluster_popup()
            self.visible_marker_types = set(frame.effective_types)
            self.atlas_lod_options = lod
            if frame.colouring is not self.colouring:
                # The key's entries belong to the old colouring.
                self.highlight = None
                self.colouring_generation += 1
            self.colouring = frame.colouring
        same_markers = frame.markers is self.input_markers or (not frame.markers and not self.input_markers)
        if not same_markers:
            self.set_markers(frame.markers, frame.selected_id)
        elif not look_changed:
            self.select_marker(frame.selected_id)
        else:
            # The clusters are keyed by content, so a new look reuses them.
            self.mark_selected(frame.selected_id)
            self.redraw_markers()

    def set_markers(self, markers: list[ImageMarker], selected_marker_id: str | None = None) -> None:
        if markers is not self.input_markers:
            self.highlight = None
        self.input_markers = markers
        self.invalidate_items()
        self.intrinsic_selection =frozenset(marker.id for marker in markers if marker.selected)
        self.interaction.close_cluster_popup()
        self.merge_trees.clear()
        # Keep the keyboard cursor if its marker survived this refresh.
        # Clearing unconditionally meant a keyboard selection wiped its own
        # cursor: arrowing to a marker notifies the window, which refreshes the
        # overlay, which landed back here — so the next arrow press started
        # over from the edge.
        self.interaction.markers_replaced({marker.id for marker in markers})
        self.source_markers = [
            replace(marker, selected=marker.selected or marker.id == selected_marker_id, metadata=marker.metadata.copy())
            for marker in markers
        ]
        self.marker_generation += 1
        self.redraw_markers()

    def mark_selected(self, selected_marker_id: str | None) -> set[str]:
        """Set which source markers are selected; return the ids that changed. No redraw."""

        changed: set[str] = set()
        for marker in self.source_markers:
            selected = marker.id in self.intrinsic_selection or marker.id == selected_marker_id
            if marker.selected != selected:
                marker.selected = selected
                changed.add(marker.id)
        return changed

    def select_marker(self, selected_marker_id: str | None) -> None:
        """Change selection without replacing geometry or invalidating clusters."""
        changed = self.mark_selected(selected_marker_id)
        if changed:
            self.redraw_markers(None if self.atlas_lod_enabled else changed)

    @property
    def markers(self) -> tuple[ImageMarker, ...]:
        """Every marker given for the image, shown at this zoom or not."""

        return tuple(self.source_markers)

    def swap_scene(self, new_level: bool) -> bool:
        """The image is about to clear its scene, which deletes the drawn items: call this first.

        Ends the number fade, and ends a running regroup, or for a
        ``new_level`` of the same image lifts it off to go on. Returns whether
        one was lifted: the redraw after the swap takes it on
        (``redraw_markers(continue_goo=...)``). Then clear the scene and call
        :meth:`scene_swapped`.
        """

        if new_level:
            return self.motion.lift()
        self.motion.dismiss()
        return False

    def scene_swapped(self, level_ratio: float | None = None) -> None:
        """The scene was cleared, and the drawn marker items went with it.

        ``level_ratio`` is set for a new level of the same image (scene units
        times the ratio): the zoom goes on, and so does a lifted regroup.
        """

        self.marker_items = []
        self.motion.new_scene(level_ratio)

    def forget_drawing(self) -> None:
        """The image was cleared: forget its items, what they showed and how they clustered."""

        self.scene_swapped()
        self.last_display_markers = []
        self.merge_trees.clear()

    def schedule_marker_redraw(self) -> None:
        """Redraw once the view stops moving, not on every frame of a motion.

        Marker shapes are in scene units, so they follow the view transform
        without a redraw. Only label visibility depends on the zoom, and that
        is cheap to update on each frame. On the Atlas tab the batch glyphs
        regroup in the frame the zoom crosses a merge (``live_regroup``). The
        full redraw comes once the motion settles; a flight's landing redraws
        at once.
        """

        if not self.atlas_lod_enabled:
            self.update_marker_detail()
        self.motion.sample(time.perf_counter())
        self.live_regroup()
        self.marker_redraw_debounce.start()

    def live_regroup(self) -> None:
        """Regroup the Atlas batch glyphs now, if the zoom has crossed a merge since they were drawn.

        With motion on, a visible view and no highlight. Only the glyphs that
        change are replaced: the new ones come in hidden and their droplets
        reveal them, so the scene, the click targets and the keyboard cursor
        always hold the true groups. Numbers, footprints and tiles wait for
        rest. Near the end of a motion the cut is at the end's scale (``Lead``).
        """

        layout = self.motion.layout
        if (layout is None or self.highlight is not None or self.image.pixmap_item is None
                or not self.atlas_lod_enabled or not self.motion.may_move() or layout[0] != self.goo_basis()):
            return
        cut = self.motion.cut_scale()
        zoom = self.camera.zoom * cut / self.camera.transform_scale()
        if self.groups_at(cut, zoom) == self.drawn_groups:
            return
        markers = [self.project_marker(marker) for marker in self.source_markers
                   if self.shown(marker) and marker.metadata.get("atlas_lod_role") in BATCH_GLYPH_ROLES]
        fresh = self.keep_cut(*self.atlas_lod_display_markers(markers, scale=cut, zoom=zoom, labels=False))
        drawn = {marker.id for marker in self.last_display_markers if is_batch_glyph(marker)}
        gone = drawn - {marker.id for marker in fresh}
        added = [marker for marker in fresh if marker.id not in drawn]
        if not gone and not added:
            return
        removed = self.take_items(lambda item: not (isinstance(marker := item.data(0), ImageMarker) and marker.id in gone))
        first_new_item = len(self.marker_items)
        by_id = {marker.id: marker for marker in self.source_markers} if self.colouring is not None else {}
        for marker in added:
            self.add_atlas_glyph(marker, by_id)
        clusters_before = {marker.id for marker in self.last_display_markers if marker.marker_type == MarkerType.BATCH_CLUSTER}
        self.last_display_markers = [marker for marker in self.last_display_markers if marker.id not in gone] + added
        self.interaction.clusters_redrawn(
            clusters_before,
            {marker.id for marker in self.last_display_markers if marker.marker_type == MarkerType.BATCH_CLUSTER},
        )
        self.regroup(self.marker_items[first_new_item:], removed)

    def redraw_at_rest(self) -> None:
        """The debounced redraw once a motion settles: a running regroup continues from where it is.

        A slow frame can let the debounce run out while the wheel or a refit
        still moves the camera; the redraw then waits for the last step.
        """

        if {"wheel", "refit"}.intersection(active_motions(self.camera)):
            self.marker_redraw_debounce.start()
            return
        self.redraw_markers(continue_goo=True)

    def redraw_markers(self, changed_ids: set[str] | None = None, *, continue_goo: bool = False) -> None:
        if changed_ids is None:
            # A full redraw is the one a pending debounce would make: it must
            # not come again and cut short the regroup this one starts.
            self.marker_redraw_debounce.stop()
            if not continue_goo:
                # A full redraw replaces the glyphs a running regroup fades in.
                self.motion.dismiss()
            else:
                self.motion.end_label_fade()
        by_id = {marker.id: marker for marker in self.source_markers} if self.colouring is not None else {}
        if changed_ids is not None:
            removed = self.take_items(lambda item: isinstance(marker := item.data(0), ImageMarker)
                                      and marker.id not in changed_ids)
        elif self.image.pixmap_item is None:
            removed = self.take_items(lambda item: False)
        else:
            display_markers = self.display_markers()
            removed = self.take_items(self.reusable(display_markers, by_id))
        if self.image.pixmap_item is None:
            self.motion.forget()
            return
        kept: dict[str, list[QGraphicsItem]] = {}
        if changed_ids is None:
            # Only the Atlas glyphs a reusable test passed are still listed.
            kept, self.marker_items = items_by_key(self.marker_items), []
            self.drawn_generation = self.item_generation
            self.interaction.clusters_redrawn(
                {marker.id for marker in self.last_display_markers if marker.marker_type == MarkerType.BATCH_CLUSTER},
                {marker.id for marker in display_markers if marker.marker_type == MarkerType.BATCH_CLUSTER},
            )
            self.last_display_markers = display_markers
        else:
            # Geometry and visibility were established by the last full draw.
            # Selection only changes paint; retain unrelated graphics items.
            selected = {marker.id: marker.selected for marker in self.source_markers if marker.id in changed_ids}
            self.last_display_markers = [replace(marker, selected=selected[marker.id])
                if marker.id in selected else marker for marker in self.last_display_markers]
            display_markers = [marker for marker in self.last_display_markers if marker.id in changed_ids]
        look = self.look()
        new_items: list[QGraphicsItem] = []
        for marker in display_markers:
            held = kept.pop(marker.id, None)
            if held is not None:
                self.marker_items.extend(held)
                continue
            first = len(self.marker_items)
            if is_batch_glyph(marker):
                self.add_atlas_glyph(marker, by_id)
            else:
                build = batch_label_items if marker.marker_type == MarkerType.BATCH_LABEL else marker_items
                for item in build(marker, look):
                    self.image.scene.addItem(item)
                    self.marker_items.append(item)
            new_items.extend(self.marker_items[first:])
        if changed_ids is None and new_items and len(new_items) < len(self.marker_items):
            self.restack()
        # A change in preview resolution moves scene units under the same
        # viewport. Keep visual weights in the reference image's units;
        # scientific marker positions and screen-sized selection rings stay.
        units = self.style_scene_units()
        for item in new_items:
            if not isinstance(item, QAbstractGraphicsShapeItem | QGraphicsLineItem):
                continue
            if item.flags() & QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations:
                continue
            pen = item.pen()
            if not pen.isCosmetic():
                pen.setWidthF(pen.widthF() * units)
                item.setPen(pen)
        if changed_ids is None:
            self.regroup(new_items, removed)
            if continue_goo and self.highlight is None:
                self.motion.fade_labels(removed, new_items)
        if self.highlight is not None:
            self.apply_highlight()
        self.update_marker_detail()

    def add_atlas_glyph(self, marker: ImageMarker, members_by_id: dict[str, ImageMarker]) -> None:
        """An Atlas batch glyph and its number on the scene, listed in ``marker_items``."""

        for item in atlas_glyph_items(marker, self.colouring, members_by_id):
            self.image.scene.addItem(item)
            self.marker_items.append(item)

    def take_items(self, keep: Callable[[QGraphicsItem], bool]) -> list[QGraphicsItem]:
        """Take every listed item ``keep`` refuses off the scene; return those that were on it.

        A listed item no longer on the image's scene is dropped, and is not
        returned: the goo must not show it as an old glyph.
        """

        scene = self.image.scene
        kept: list[QGraphicsItem] = []
        removed: list[QGraphicsItem] = []
        for item in self.marker_items:
            if keep(item):
                kept.append(item)
            elif item.scene() is scene:
                scene.removeItem(item)
                removed.append(item)
        self.marker_items = kept
        return removed

    def reusable(self, display_markers: list[ImageMarker],
                 members_by_id: dict[str, ImageMarker]) -> Callable[[QGraphicsItem], bool]:
        """Which listed Atlas glyphs a full redraw keeps, and does not build again (O21 Q2).

        A glyph or its number is kept when it is on the scene, was drawn at
        this generation, and its marker equals the new one with its id; a cluster coloured
        from its members also needs the same members. Every other item reads
        the zoom or the style units, and is built again.
        """

        glyphs = [marker for marker in display_markers if is_batch_glyph(marker)]
        wanted = {marker.id: marker for marker in glyphs}
        if not self.atlas_lod_enabled or self.drawn_generation != self.item_generation or len(wanted) != len(glyphs):
            return lambda item: False

        scene = self.image.scene

        def keep(item: QGraphicsItem) -> bool:
            marker = item.data(0)
            if item.scene() is not scene or not isinstance(marker, ImageMarker) or wanted.get(marker.id) != marker:
                return False
            if isinstance(item, AtlasLodMarkerItem):
                return item.members == glyph_members(marker, self.colouring, members_by_id)
            return item.data(1) == "atlas_batch_label"

        return keep

    def restack(self) -> None:
        """Stack the listed items in list order among equal z-values, as if each was added again.

        Kept glyphs were added before the new ones: without this, a new glyph
        would draw over, and take the press of, a kept neighbour drawn after
        it. A glyph under the pointer is stacked by its z-value at rest.
        """

        groups: dict[float, list[QGraphicsItem]] = {}
        for item in self.marker_items:
            z = item.resting_z() if isinstance(item, AtlasLodMarkerItem) else item.zValue()
            groups.setdefault(z, []).append(item)
        for group in groups.values():
            for lower, upper in zip(group[-2::-1], group[:0:-1]):
                lower.stackBefore(upper)

    def goo_basis(self) -> GlyphBasis:
        """What the batch glyphs were drawn from, apart from the zoom: a regroup moves only within one."""

        image = self.image
        return GlyphBasis(
            self.marker_generation,
            self.colouring_generation,
            frozenset(self.visible_marker_types),
            tuple(sorted(self.atlas_lod_options.items())),
            image.current_image_key,
            image.current_image_shape,
        )

    def regroup(self, new_items: list[QGraphicsItem], old_items: list[QGraphicsItem] = ()) -> None:
        """Let the Atlas batch glyphs bud apart or flow together if only the zoom regrouped them.

        ``old_items`` are the glyphs the redraw took away: those that regroup fade out.
        """

        if not self.atlas_lod_enabled:
            self.motion.forget()
            return
        blobs = blobs_from_markers(self.last_display_markers, self.colouring)
        # A highlight dims glyphs and numbers by their opacity: they change at once (no fade).
        self.motion.regroup((self.goo_basis(), self.drawn_groups), blobs, new_items, old_items,
                            animate=self.highlight is None)

    def settle_for_input(self) -> None:
        """Before a press, a double-click or a navigation key: every glyph in full, in the groups of this scale.

        The lead may have drawn the groups of where a motion was going; the
        press stopped it short of there.
        """

        self.motion.dismiss()
        if (self.atlas_lod_enabled and self.motion.layout is not None and self.image.pixmap_item is not None
                and self.groups_at(self.camera.transform_scale(), self.camera.zoom) != self.drawn_groups):
            self.redraw_markers()

    def style_scene_units(self) -> float:
        """Displayed scene units per reference pixel, independent of zoom."""
        image = self.image
        if image.current_image_shape is None or image.overlay_reference_size is None:
            return 1.0
        return image.current_image_shape[1] / max(1, image.overlay_reference_size[0])

    def look(self) -> MarkerLook:
        """What the item builders read for this redraw (``marker_item_factory``)."""

        return MarkerLook(self.style_scene_units(), self.camera.transform_scale(), self.image.current_image_shape,
                          frozenset(self.visible_marker_types), self.atlas_lod_enabled,
                          frozenset(self.interaction.exposure_highlights))

    def update_marker_detail(self) -> None:
        scale = self.camera.transform_scale() * self.style_scene_units()
        for item in self.marker_items:
            marker = item.data(0)
            if isinstance(marker, ImageMarker) and item.data(1) == "batch_label":
                item.setVisible(True)
            elif isinstance(marker, ImageMarker) and item.data(1) == "label":
                show_medium_label = marker.marker_type in {MarkerType.BATCH_POSITION, MarkerType.SEARCH_MAP, MarkerType.OVERVIEW}
                item.setVisible(marker.selected or scale >= HIGH_DETAIL_SCALE or (scale >= MEDIUM_DETAIL_SCALE and show_medium_label))

    def shown(self, marker: ImageMarker) -> bool:
        return bool(
            marker.visible
            and not marker.unresolved
            and marker.marker_type in self.visible_marker_types
            and (marker.x is not None or marker.bbox is not None or marker.polygon)
        )

    def display_markers(self) -> list[ImageMarker]:
        markers = [self.project_marker(marker) for marker in self.source_markers if self.shown(marker)]
        if not self.atlas_lod_enabled:
            return markers
        return self.keep_cut(*self.atlas_lod_display_markers(markers))

    def keep_cut(self, markers: list[ImageMarker], tree: MergeTree, cut: GroupCut) -> list[ImageMarker]:
        """The batch glyphs about to be drawn come from ``tree`` at ``cut``: remember both for the next regroup."""

        self.drawn_tree, self.drawn_groups = tree, cut
        return markers

    def groups_at(self, scale: float, zoom: float) -> GroupCut | None:
        """Which cut of the drawn merge tree holds at ``scale`` and logical ``zoom``."""

        return groups_at(self.drawn_tree, self.drawn_groups, scale, zoom,
                         clustering=self.atlas_lod_options[ATLAS_LOD_CLUSTER])

    def atlas_lod_display_markers(
        self,
        markers: list[ImageMarker],
        *,
        scale: float | None = None,
        zoom: float | None = None,
        labels: bool | None = None,
    ) -> tuple[list[ImageMarker], MergeTree, GroupCut]:
        """The Atlas markers to draw: at the camera's scale and zoom, or at ``scale`` and ``zoom``.

        Also gives the merge tree of the batch positions and the cut drawn, for
        the caller that draws them to keep (``keep_cut``).
        """

        return atlas_display_markers(
            markers,
            scale=self.camera.transform_scale() if scale is None else scale,
            zoom=self.camera.zoom if zoom is None else zoom,
            options=self.atlas_lod_options,
            labels=labels,
            image_key=self.image.current_image_key,
            cursor_id=self.interaction.keyboard_marker_id,
            trees=self.merge_trees,
        )

    def project_marker(self, marker: ImageMarker) -> ImageMarker:
        """``marker`` in the shown image's pixels, by the PDF's projection; a copy when no image is shown."""
        shape = self.image.current_image_shape
        if shape is None:
            return replace(marker, metadata=marker.metadata.copy())
        return project_marker_to_size(marker, (shape[1], shape[0]))

"""The Atlas batch glyphs: which to draw at a zoom, their items, and what they were drawn from (display only).

``atlas_display_markers`` splits an Atlas's markers into what a zoom shows:
the search-map footprints, tiles and exposures large enough to see, and the
batch positions as leaves and clusters by the shared Atlas rule
(``services/atlas_lod.py``, which the PDF follows). ``atlas_glyph_items``
builds a glyph's scene items; the marker layer adds them and is their one
owner. A regroup moves glyphs only between two drawings of the same
``GlyphBasis``; the ``GroupCut`` says which groups were drawn. Both are plain
values, compared by content.
"""
from __future__ import annotations

from collections.abc import Mapping, MutableMapping
from dataclasses import dataclass
import hashlib

from PySide6.QtWidgets import QGraphicsItem

from tomography_session_browser.domain.markers import AtlasLodRole, ImageMarker, MarkerType
from tomography_session_browser.presentation.atlas_colouring import AtlasColouring
from tomography_session_browser.services.atlas_lod import atlas_batch_view, atlas_cluster_inputs
from tomography_session_browser.services.atlas_marker_style import LEAF_DIAMETER_DP
from tomography_session_browser.services.batch_label_service import AtlasLabelPlacement
from tomography_session_browser.services.marker_clustering import (
    NO_CLUSTER_ABOVE_ZOOM,
    PER_EXPOSURE_MIN_SCREEN_PX,
    SEARCH_MAP_FOOTPRINT_MIN_SCREEN_PX,
    SEARCH_MAP_TILE_MIN_SCREEN_PX,
    MergeTree,
    marker_set_fingerprint,
    merge_tree,
    screen_extent_visible,
)
from tomography_session_browser.ui.viewer.atlas_lod_items import AtlasLodLabelItem, AtlasLodMarkerItem
from tomography_session_browser.ui.viewer.constants import (
    ATLAS_LOD_CLUSTER,
    ATLAS_LOD_EXPOSURES,
    ATLAS_LOD_LABELS,
    ATLAS_LOD_TILE_GRIDS,
)
from tomography_session_browser.ui.viewer.marker_paint import marker_scene_extent


@dataclass(frozen=True, slots=True)
class GlyphBasis:
    """What the batch glyphs were drawn from, apart from the zoom."""

    #: Goes up each time the layer takes a new marker list.
    markers: int
    #: Goes up each time the layer takes a new colouring.
    colouring: int
    types: frozenset[str]
    lod: tuple[tuple[str, bool], ...]
    image_key: object
    image_shape: tuple[int, int] | None

    def same_image(self, other: GlyphBasis) -> bool:
        """The same in all but the image's shape: another level of the same image."""

        return (self.markers, self.colouring, self.types, self.lod, self.image_key) == (
            other.markers, other.colouring, other.types, other.lod, other.image_key)


@dataclass(frozen=True, slots=True)
class GroupCut:
    """Which groups of a marker set were drawn: its merge tree (by the set's fingerprint) and the level.

    ``level`` is ``None`` when every position stands alone (clustering off,
    or zoomed in past ``NO_CLUSTER_ABOVE_ZOOM``).
    """

    tree: str
    level: int | None


def batch_cluster_id(scope_id: object, member_ids: tuple[str, ...]) -> str:
    """A cluster's id, from its members: the same positions keep one id at every zoom."""

    digest = hashlib.sha256("\0".join(sorted(member_ids)).encode("utf-8")).hexdigest()
    return f"{scope_id}:batch-cluster:{digest[:16]}"


def cut_of(key: str, tree: MergeTree, scale: float, zoom: float, *, clustering: bool) -> GroupCut:
    """The one rule for when every position stands alone: clustering off, or zoomed in past the limit."""

    if not clustering or zoom >= NO_CLUSTER_ABOVE_ZOOM:
        return GroupCut(key, None)
    return GroupCut(key, tree.level(scale))


def groups_at(tree: MergeTree | None, drawn: GroupCut | None, scale: float, zoom: float, *,
              clustering: bool) -> GroupCut | None:
    """Which cut of the drawn ``tree`` holds at ``scale`` and logical ``zoom``; ``None`` if none was drawn."""

    if tree is None or drawn is None:
        return None
    return cut_of(drawn.tree, tree, scale, zoom, clustering=clustering)


def atlas_display_markers(
    markers: list[ImageMarker],
    *,
    scale: float,
    zoom: float,
    options: Mapping[str, bool],
    labels: bool | None,
    image_key: object,
    cursor_id: str | None,
    trees: MutableMapping[str, MergeTree],
) -> tuple[list[ImageMarker], MergeTree, GroupCut]:
    """The Atlas markers to draw at ``scale`` and logical ``zoom``, the batch positions' merge tree and the cut drawn.

    ``options`` are the Atlas overlay options; ``labels`` overrides the
    numbers option. ``image_key`` names the clusters when no batch position
    has a source. ``cursor_id`` is the keyboard cursor's marker. ``trees`` is
    the caller's merge-tree cache, by fingerprint: a new tree is added to it.
    """

    screen_scale, logical_zoom = scale, zoom
    static_markers: list[ImageMarker] = []
    batch_markers: list[ImageMarker] = []
    unattributed: list[ImageMarker] = []
    for marker in markers:
        role = marker.metadata.get("atlas_lod_role")
        if role == AtlasLodRole.BATCH_POSITION:
            batch_markers.append(marker)
            continue
        if role == AtlasLodRole.UNATTRIBUTED:
            unattributed.append(marker)
            continue
        if role == AtlasLodRole.SEARCH_MAP_FOOTPRINT:
            if marker.bbox is not None and screen_extent_visible(
                marker.bbox[2],
                marker.bbox[3],
                screen_scale=screen_scale,
                threshold_px=SEARCH_MAP_FOOTPRINT_MIN_SCREEN_PX,
            ):
                static_markers.append(marker)
            continue
        if role == AtlasLodRole.SEARCH_MAP_TILE:
            if (
                options[ATLAS_LOD_TILE_GRIDS]
                and marker.bbox is not None
                and screen_extent_visible(
                    marker.bbox[2],
                    marker.bbox[3],
                    screen_scale=screen_scale,
                    threshold_px=SEARCH_MAP_TILE_MIN_SCREEN_PX,
                    use_short_edge=True,
                )
            ):
                static_markers.append(marker)
            continue
        if role == AtlasLodRole.PER_EXPOSURE:
            width, height = marker_scene_extent(marker)
            if (
                options[ATLAS_LOD_EXPOSURES]
                and screen_extent_visible(
                    width,
                    height,
                    screen_scale=screen_scale,
                    threshold_px=PER_EXPOSURE_MIN_SCREEN_PX,
                    use_short_edge=True,
                )
            ):
                static_markers.append(marker)
            continue
        static_markers.append(marker)

    cluster_inputs = atlas_cluster_inputs(batch_markers)
    scope_id = next(
        (marker.source_object_id for marker in batch_markers if marker.source_object_id),
        image_key,
    )
    fingerprint = marker_set_fingerprint(cluster_inputs)
    # One tree per marker set: building it is the costly part (about 38 ms
    # at 1,000 positions); a cut of it is cheap, so no grouping is cached.
    tree = trees.get(fingerprint)
    if tree is None:
        tree = trees[fingerprint] = merge_tree(cluster_inputs)

    # Which positions are leaves, which merge, and which get numbers is
    # the shared Atlas rule (services/atlas_lod.py), which the PDF follows.
    view = atlas_batch_view(
        batch_markers,
        unattributed,
        screen_scale=screen_scale,
        logical_zoom=logical_zoom,
        clustering=options[ATLAS_LOD_CLUSTER],
        labels=options[ATLAS_LOD_LABELS] if labels is None else labels,
        tree=tree,
    )
    cluster_markers_out: list[ImageMarker] = []
    for cluster, members in view.clusters:
        cluster_id = batch_cluster_id(scope_id, cluster.member_ids)
        summaries = [
            f"{member.label or member.id}: {(member.status or 'unknown').title()}"
            for member in members
        ]
        status_counts = dict(cluster.status_counts)
        cluster_markers_out.append(
            ImageMarker(
                id=cluster_id,
                marker_type=MarkerType.BATCH_CLUSTER,
                linked_object_id=None,
                source_object_id=str(scope_id) if scope_id is not None else None,
                x=cluster.centroid_scene[0],
                y=cluster.centroid_scene[1],
                radius=cluster.diameter_px / (2 * max(screen_scale, 0.01)),
                tooltip="\n".join(
                    [f"{len(members)} batch positions", *summaries]
                ),
                status=cluster.status,
                # The group that holds the selection takes its mark (J7); the
                # grouping, which the PDF shares, does not change.
                selected=cursor_id == cluster_id or any(member.selected for member in members),
                metadata={
                    "diameter_px": cluster.diameter_px,
                    "member_ids": cluster.member_ids,
                    "member_bounds_scene": cluster.bounds_scene,
                    "status_counts": status_counts,
                    "navigation_enabled": True,
                },
            )
        )

    leaves = list(view.leaves)
    for leaf in leaves:
        placement = view.labels.get(leaf.id)
        if placement is None:
            leaf.label = None
        else:
            leaf.metadata["atlas_label_placement"] = placement
        leaf.selected = leaf.selected or leaf.id == cursor_id
        leaf.metadata["diameter_px"] = LEAF_DIAMETER_DP
    cut = cut_of(fingerprint, tree, screen_scale, logical_zoom, clustering=options[ATLAS_LOD_CLUSTER])
    return static_markers + cluster_markers_out + leaves, tree, cut


def glyph_members(marker: ImageMarker, colouring: AtlasColouring | None,
                  members_by_id: Mapping[str, ImageMarker]) -> tuple[ImageMarker, ...]:
    """The members a cluster's ring is coloured from: none without a colouring, or for a leaf."""

    if colouring is None or marker.marker_type != MarkerType.BATCH_CLUSTER:
        return ()
    return tuple(members_by_id[member] for member in marker.metadata.get("member_ids", ()) if member in members_by_id)


def atlas_glyph_items(marker: ImageMarker, colouring: AtlasColouring | None,
                      members_by_id: Mapping[str, ImageMarker]) -> list[QGraphicsItem]:
    """An Atlas batch glyph (a leaf or a cluster), and a leaf's number if it has a place: not yet on a scene."""

    shape = AtlasLodMarkerItem(marker, colouring, glyph_members(marker, colouring, members_by_id))
    shape.setPos(float(marker.x or 0.0), float(marker.y or 0.0))
    shape.setData(0, marker)
    explanation = colouring.explanation_for(marker) if colouring is not None else ""
    shape.setToolTip("\n".join(text for text in (marker.tooltip or marker.label or marker.marker_type,
                                                   explanation) if text))
    placement = marker.metadata.get("atlas_label_placement")
    if not marker.label or marker.marker_type == MarkerType.BATCH_CLUSTER or not isinstance(placement, AtlasLabelPlacement):
        return [shape]
    label = AtlasLodLabelItem(marker, placement)
    label.setPos(float(marker.x or 0.0), float(marker.y or 0.0))
    label.setZValue(35)
    label.setData(0, marker)
    label.setData(1, "atlas_batch_label")
    label.setToolTip(marker.tooltip or marker.label)
    return [shape, label]


__all__ = [
    "GlyphBasis",
    "GroupCut",
    "atlas_display_markers",
    "atlas_glyph_items",
    "batch_cluster_id",
    "cut_of",
    "glyph_members",
    "groups_at",
]

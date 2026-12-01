"""Choose arrival markers from derived markers, preserving existing priorities.

Every arrival rule returns an ``Arrival`` or a ``NoArrival`` with its reason.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from tomography_session_browser.domain.markers import AtlasLodRole, ImageMarker, MarkerType
from tomography_session_browser.domain.models import (
    BatchPosition,
    Overview,
    SearchMap,
    SearchTile,
    TiltSeries,
)
from .exposures import (
    exposure_area_id,
    preferred_navigation_marker,
    exact_exposure_candidates,
    preferred_batch_marker,
    marker_exposure_match_key,
    exposure_index_for_marker,
    coerce_exposure_index,
    unique_preferred_exposure_marker,
)
from .models import Arrival, NoArrival
from .resolvers import resolve_search_tile_tilt_series, resolve_search_tile_batch_position


def atlas_arrival_marker(
    region: Iterable[tuple[str, str, str | None]],
    markers: Iterable[ImageMarker],
) -> tuple[str, str | None] | None:
    """Find the most exact drawn Atlas marker, excluding reconstructed map tiles."""
    markers = list(markers)
    return next(
        ((marker.id, kind) for marker_type, linked_id, kind in region for marker in markers
         if marker.marker_type == marker_type and marker.linked_object_id == linked_id
         and marker.metadata.get("atlas_lod_role") != AtlasLodRole.SEARCH_MAP_TILE),
        None,
    )


def batch_arrival(
    batch: BatchPosition,
    markers: Iterable[ImageMarker],
    *,
    tilt: TiltSeries | None = None,
    tile: SearchTile | None = None,
) -> Arrival | NoArrival:
    """Where every arrival on the Batch positions tab lands, from its evidence.

    1. A known tilt series (the source, or the tile's resolved one): its exact
       exposure. Several are a tie, none is no match; this never falls through.
    2. A tile with no resolved tilt series that names an exposure: that
       exposure, by area name. Several are a tie (rule 6b), none no match.
    3. No exposure evidence: the first exposure area (rule 6a), a stand-in
       that is not exact, so the image opens at fit.

    It never lands on the batch image's coordinate-less tilt-series marker.
    """

    markers = list(markers)
    if tilt is not None:
        return _one_exposure(exact_exposure_candidates(markers, tilt, batch=batch))
    if tile is not None and _named_exposure(tile):
        return _one_exposure(search_tile_named_exposures(tile, markers))
    marker = preferred_batch_marker(markers, batch)
    return Arrival(marker.id, exact=False) if marker is not None else NoArrival("none_drawn")


def _one_exposure(candidates: list[ImageMarker]) -> Arrival | NoArrival:
    if not candidates:
        return NoArrival("unmatched")
    marker_id = single_exposure(candidates)
    return Arrival(marker_id) if marker_id is not None else NoArrival("tied")


def _found(marker: ImageMarker | None) -> Arrival | NoArrival:
    """A rule that finds one marker or none: the marker is exact, none is no match."""

    return Arrival(marker.id) if marker is not None else NoArrival("unmatched")


def tilt_batch_arrival(
    target: BatchPosition,
    tilt: TiltSeries,
    *,
    markers: Iterable[ImageMarker],
    **_kwargs: Any,
) -> Arrival | NoArrival:
    """Tilt series -> Batch: the tilt series' own exposure, or nothing."""

    return batch_arrival(target, markers, tilt=tilt)


def search_tile_batch_arrival(
    target: BatchPosition,
    search_tile: SearchTile,
    *,
    markers: Iterable[ImageMarker],
    tilt_series: Iterable[TiltSeries],
    **_kwargs: Any,
) -> Arrival | NoArrival:
    """Search tile -> Batch: the exposure the tile was acquired for."""

    tilt = resolve_search_tile_tilt_series(search_tile, tilt_series=tilt_series).target
    return batch_arrival(target, markers, tilt=tilt, tile=search_tile)


def batch_marker_batch_arrival(
    target: BatchPosition,
    _source: Any,
    *,
    markers: Iterable[ImageMarker],
) -> Arrival | NoArrival:
    """A batch position reached with no exposure evidence (a batch marker, say)."""

    return batch_arrival(target, markers)


def tilt_arrival(
    target: Any,
    tilt: TiltSeries,
    *,
    batch: BatchPosition | None,
    markers: Iterable[ImageMarker],
) -> Arrival | NoArrival:
    """A tilt series' marker on a tab other than Batch positions (that tab: ``tilt_batch_arrival``)."""

    return _found(preferred_navigation_marker(list(markers), tilt, batch=batch))


def search_tile_arrival(
    target: Any,
    search_tile: SearchTile,
    *,
    markers: Iterable[ImageMarker],
    tilt_series: Iterable[TiltSeries],
    batch_positions: Iterable[BatchPosition],
) -> Arrival | NoArrival:
    """A search tile's marker on a tab other than Batch positions (that tab: ``search_tile_batch_arrival``)."""

    if isinstance(target, TiltSeries):
        return NoArrival("unmatched")
    markers = list(markers)
    linked_tilt = resolve_search_tile_tilt_series(search_tile, tilt_series=tilt_series).target
    batch = resolve_search_tile_batch_position(search_tile, batch_positions=batch_positions).target
    if linked_tilt is not None:
        marker = preferred_navigation_marker(markers, linked_tilt, batch=batch)
        if marker is not None:
            return Arrival(marker.id)
    if batch is None:
        return NoArrival("unmatched")
    return _found(next((item for item in markers if item.linked_object_id == batch.id), None))


def batch_position_arrival(
    target: Any,
    batch_position: BatchPosition,
    *,
    markers: Iterable[ImageMarker],
) -> Arrival | NoArrival:
    return _found(preferred_batch_marker(list(markers), batch_position))


def search_map_arrival(
    target: Any,
    search_map: SearchMap,
    *,
    markers: Iterable[ImageMarker],
) -> Arrival | NoArrival:
    """Find the marker on ``target`` that represents ``search_map`` whole.

    The Overview draws a Search map as one region, or, once it has more
    than one tile, as a grid of reconstructed tiles with no marker for
    the whole map. Taking the first marker linked to the map then picked
    one tile and ringed an arbitrary corner, so a grid selects nothing:
    the Overview opens at fit with the map in view.
    """

    if not isinstance(target, Overview):
        return NoArrival("unmatched")
    markers = list(markers)
    return _found(next(
        (
            item
            for item in markers
            if item.linked_object_id == search_map.id
            and item.marker_type == MarkerType.SEARCH_MAP
            and item.metadata.get("tile_index") is None
        ),
        None,
    ))


def single_exposure(candidates: list[ImageMarker]) -> str | None:
    """The first candidate when every candidate draws one exposure (its area
    and camera field of view, say); ``None`` when they draw several."""

    if candidates and len({exposure_area_id(marker) for marker in candidates}) == 1:
        return candidates[0].id
    return None


def _named_exposure(search_tile: SearchTile) -> str:
    return str(search_tile.metadata.get("ExposureAreaName") or "").strip().casefold()


def search_tile_named_exposures(
    search_tile: SearchTile,
    markers: Iterable[ImageMarker],
    *,
    exposure_area_available: bool = True,
) -> list[ImageMarker]:
    """The markers drawing the exposure the tile is named for, areas first.

    A tile with no such marker has nothing to say about its default highlight.
    Several exposures sharing the name are a tie for ``single_exposure`` to
    refuse. A camera field stands in for its area when the area's type is off.
    """

    area_name = _named_exposure(search_tile)
    if not area_name:
        return []
    named = [marker for marker in markers if str(marker.metadata.get("area_name") or "").strip().casefold() == area_name]
    areas = [marker for marker in named if marker.marker_type == MarkerType.EXPOSURE_AREA] if exposure_area_available else []
    return [*areas, *(marker for marker in named if marker.marker_type == MarkerType.CAMERA_FOV)]


def exposure_search_arrival(
    target: SearchTile,
    source_marker: ImageMarker | None,
    *,
    markers: Iterable[ImageMarker],
) -> Arrival | NoArrival:
    """The exposure to highlight on arriving at search tile ``target``.

    The selected marker's exposure key first; the tile's area name only when
    the key matches nothing. Matches that draw more than one exposure are a
    tie: nothing is highlighted, and the area name does not stand in for a
    tied key (divergence-register rule 6b). The jump's destination is decided
    elsewhere and does not depend on this.
    """

    if source_marker is None:
        return NoArrival("unmatched")
    exposures = [
        marker for marker in markers if marker.marker_type in {MarkerType.EXPOSURE_AREA, MarkerType.CAMERA_FOV}
    ]
    marker_key = marker_exposure_match_key(source_marker)
    if marker_key:
        exact = [marker for marker in exposures if marker_exposure_match_key(marker) == marker_key]
        if exact:
            return _one_exposure(exact)
    area_name = _named_exposure(target)
    if area_name:
        return _one_exposure(
            [marker for marker in exposures if str(marker.metadata.get("area_name") or "").strip().casefold() == area_name]
        )
    return NoArrival("unmatched")


def exposure_context_arrival(
    target: Overview | SearchMap | BatchPosition,
    source_marker: ImageMarker,
    *,
    markers: Iterable[ImageMarker],
    batch: BatchPosition | None,
) -> Arrival | NoArrival:
    """Find the same batch exposure on another image context.

    Marker IDs include their source image ID, so an exposure selected on a
    Search map cannot be selected verbatim on its Overview. Match the
    display-only exposure identity instead: batch position first, then
    exposure index; the area name only when there is no index or it matches
    nothing. Several matches with no single preferred one are a tie.
    """

    if source_marker.marker_type not in {
        MarkerType.EXPOSURE_AREA,
        MarkerType.CAMERA_FOV,
    }:
        return NoArrival("unmatched")
    batch_id = (
        batch.id
        if batch is not None
        else str(
            source_marker.metadata.get("batch_id")
            or source_marker.linked_object_id
            or ""
        )
    )
    if not batch_id:
        return NoArrival("unmatched")

    candidates = [
        marker
        for marker in markers
        if marker.marker_type
        in {MarkerType.EXPOSURE_AREA, MarkerType.CAMERA_FOV}
        and str(marker.metadata.get("batch_id") or marker.linked_object_id or "")
        == batch_id
    ]
    if not candidates:
        return NoArrival("unmatched")

    source_index = (
        exposure_index_for_marker(source_marker, batch)
        if batch is not None
        else coerce_exposure_index(
            source_marker.metadata.get("exposure_index")
        )
    )
    if source_index is not None:
        indexed = [
            marker
            for marker in candidates
            if (
                exposure_index_for_marker(marker, batch)
                if batch is not None
                else coerce_exposure_index(
                    marker.metadata.get("exposure_index")
                )
            )
            == source_index
        ]
        if indexed:
            # An index that matches several exposures is a tie: the area name
            # does not stand in for it (AGENTS.md; divergence-register rule 6b).
            preferred = unique_preferred_exposure_marker(indexed)
            return Arrival(preferred.id) if preferred is not None else NoArrival("tied")

    source_key = marker_exposure_match_key(source_marker)
    if source_key:
        named = [
            marker
            for marker in candidates
            if marker_exposure_match_key(marker) == source_key
        ]
        preferred = unique_preferred_exposure_marker(named)
        if preferred is not None:
            return Arrival(preferred.id)
        if named:
            return NoArrival("tied")
    return NoArrival("unmatched")

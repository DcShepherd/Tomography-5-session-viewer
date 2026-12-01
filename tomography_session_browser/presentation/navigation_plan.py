"""One navigation plan for button state and execution, with lazy arrivals."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from functools import cached_property, partial
from types import MappingProxyType
from typing import Any, Literal, Protocol, get_args

from tomography_session_browser.domain.display_names import (
    format_overview_display_name,
    format_search_tile_display_name,
)
from tomography_session_browser.domain.identity import entity_key_text
from tomography_session_browser.domain.markers import ImageMarker, MarkerType
from tomography_session_browser.domain.models import (
    Atlas,
    BatchPosition,
    Overview,
    SearchMap,
    SearchTile,
    TiltSeries,
)
from tomography_session_browser.domain.project_stack import ProjectStack
from tomography_session_browser.domain.status import ValidationStatus
from tomography_session_browser.presentation.navigation_context import NavigationContext
from tomography_session_browser.presentation.workspace import EntityKind, Scope, Workspace
from tomography_session_browser.services.markers.builders import markers_for_object
from tomography_session_browser.services.markers.context import MarkerContext
from tomography_session_browser.services.navigation import (
    Arrival,
    NavigationResolution,
    NoArrival,
    SelectionNeed,
    resolve_search_map_overview,
)
from tomography_session_browser.services.navigation.arrival import (
    batch_marker_batch_arrival,
    search_tile_batch_arrival,
    tilt_batch_arrival,
    tilt_arrival,
    search_tile_arrival,
    batch_position_arrival,
    search_map_arrival,
    exposure_search_arrival,
    exposure_context_arrival,
)
from tomography_session_browser.services.navigation.exposures import EXPOSURE_SEARCH_SHARED_PROVENANCE

JumpKey = Literal["atlas", "overview", "search_map", "search", "batch", "tilt_series", "tomograms"]
JUMP_LABELS: Mapping[JumpKey, str] = MappingProxyType({
    "atlas": "Atlas", "overview": "Overview", "search_map": "Search map",
    "search": "Search tile", "batch": "Batch", "tilt_series": "Tilt series", "tomograms": "Tomograms",
})
#: The jumps in Linked-strip order (the image hierarchy, out to in).
JUMP_ORDER: tuple[str, ...] = get_args(JumpKey)
#: A jump that only follows another one: Tomograms waits for the Tilt series
#: jump, so a reason line that names Tilt series does not name it again.
JUMP_FOLLOWS: Mapping[str, str] = MappingProxyType({"tomograms": "tilt_series"})
_LABEL_FOR: dict[str, str] = {str(key): label for key, label in JUMP_LABELS.items()}
#: What each selection need asks the user to select, in the reason line.
_NEED_OBJECTS: Mapping[SelectionNeed, str] = MappingProxyType({SelectionNeed.EXPOSURE_AREA: "an exposure area"})


class WaitingJump(Protocol):
    @property
    def key(self) -> str: ...
    @property
    def enabled(self) -> bool: ...
    @property
    def selection_needed(self) -> SelectionNeed | None: ...


def join_names(names: Iterable[str]) -> str:
    """``A``, ``A and B``, ``A, B and C``."""

    items = list(names)
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def selection_sentences(actions: Iterable[WaitingJump]) -> tuple[str, ...]:
    """One sentence for each selection that disabled jumps wait for (D9 V1.2).

    The jumps that wait for the same selection share the sentence, which names
    their buttons in strip order: "Select an exposure area to open Search tile,
    Batch and Tilt series." A jump that follows a named one is not named again.
    """

    waiting: dict[SelectionNeed, list[str]] = {}
    for action in actions:
        if not action.enabled and action.selection_needed is not None:
            waiting.setdefault(action.selection_needed, []).append(action.key)
    sentences = []
    for need, keys in waiting.items():
        named = [key for key in keys if JUMP_FOLLOWS.get(key) not in keys]
        named.sort(key=lambda key: JUMP_ORDER.index(key) if key in JUMP_ORDER else len(JUMP_ORDER))
        labels = [_LABEL_FOR.get(key, key) for key in named]
        sentences.append(f"Select {_NEED_OBJECTS[need]} to open {join_names(labels)}.")
    return tuple(sentences)


@dataclass(frozen=True, slots=True)
class ReconstructionJump:
    #: The verified session series; ``None`` for a project stack, whose tomograms
    #: are those of its own series in its own project.
    parent_key: str | None
    candidates: tuple[str, ...]


@dataclass(frozen=True)
class Jump:
    resolution: NavigationResolution
    tooltip: str
    #: Where the jump lands, worked out only if it runs.
    arrival: Callable[[], Arrival | NoArrival] | None = None
    frame: bool = True
    atlas_arrival: Callable[[], tuple[tuple[str, str, str | None], ...]] | None = None
    #: When the arrival rule matches nothing, clear the destination's selection
    #: rather than leave the viewer's default highlight standing in for it.
    clear_unmatched_arrival: bool = False
    message: str = ""
    frame_index: int | None = None
    highlight_summary: bool = False
    reconstruction: ReconstructionJump | None = None

    @property
    def enabled(self) -> bool:
        return self.resolution.navigable or bool(self.reconstruction and self.reconstruction.candidates)

    @cached_property
    def arrival_result(self) -> Arrival | NoArrival:
        """Project a destination's markers once, only if the jump is executed."""
        return self.arrival() if self.arrival is not None else NoArrival("unmatched")

    @property
    def arrival_marker_id(self) -> str | None:
        arrival = self.arrival_result
        return arrival.marker_id if isinstance(arrival, Arrival) else None

    @cached_property
    def atlas_region(self) -> tuple[tuple[str, str, str | None], ...]:
        return self.atlas_arrival() if self.atlas_arrival is not None else ()


def _label(value: Any, context: NavigationContext) -> str:
    if isinstance(value, Overview):
        return format_overview_display_name(value.name)
    if isinstance(value, SearchTile):
        return format_search_tile_display_name(value.name, value.search_map_name)
    if isinstance(value, Atlas):
        return context.workspace.viewer_atlas_label(value)
    return getattr(value, "name", None) or value.id


def _tooltip(explanation: str, target: Any, context: NavigationContext) -> str:
    if target is None:
        return explanation
    separator = " " if explanation.endswith(".") else ". "
    return f"{explanation}{separator}Target: {_label(target, context)}."


def _linked_tooltip(kind: str, resolution: NavigationResolution, context: NavigationContext, inferred: str = "") -> str:
    if resolution.navigable:
        return f"Open linked {kind}: {_label(resolution.target, context)}"
    if resolution.ambiguous and resolution.explanation:
        # The resolver's own words, which name the candidates: "no link" would
        # say the metadata is silent where it in fact disagrees.
        return resolution.explanation
    return f"No linked {kind} found.{inferred}"


def _markers(target: Any, context: NavigationContext, marker_context: MarkerContext):
    # Keep early guards in arrival.py lazy, and never project while building buttons.
    yield from context.marker_provider(target, context=marker_context)


def _jump(resolution: NavigationResolution, tooltip: str, arrival_rule: Callable[..., Any],
          context: NavigationContext, marker_context: MarkerContext, source: Any, *,
          clear_unmatched: bool = False, **kwargs) -> Jump:
    """``arrival_rule`` returns an ``Arrival`` or a ``NoArrival``; it is called
    as ``rule(target, source, markers=…)`` only if the jump runs."""
    arrival = None
    if resolution.navigable:
        arrival = partial(arrival_rule, resolution.target, source,
                          markers=_markers(resolution.target, context, marker_context), **kwargs)
    return Jump(resolution, tooltip, arrival, clear_unmatched_arrival=clear_unmatched)


def _tilt(source: TiltSeries, context: NavigationContext) -> dict[JumpKey, Jump]:
    targets, markers = context.resolve_tilt_navigation(source)
    inferred = f" Inferred group: {targets.inferred_batch_label}." if targets.inferred_batch_label else ""
    resolutions: dict[JumpKey, tuple[NavigationResolution, str]] = {
        "batch": (targets.batch_position_resolution, "batch position"),
        "search": (targets.search_tile_resolution, "search tile"),
        "search_map": (targets.search_map_resolution, "search map"),
        "overview": (targets.overview_resolution, "overview"),
    }
    return {key: _jump(resolution, _linked_tooltip(kind, resolution, context, inferred),
                       tilt_batch_arrival if key == "batch" else tilt_arrival,
                       context, markers, source, batch=targets.batch_position,
                       clear_unmatched=key == "batch")
            for key, (resolution, kind) in resolutions.items()}


def _tile(source: SearchTile, context: NavigationContext) -> dict[JumpKey, Jump]:
    markers = context.marker_context_for(source)
    map_resolution = context.search_map_resolution_for_search_tile(source, markers)
    overview = (resolve_search_map_overview(map_resolution.target, overviews=markers.overviews)
                if map_resolution.navigable and map_resolution.target is not None else map_resolution)
    resolutions: dict[JumpKey, tuple[NavigationResolution, str]] = {
        "batch": (context.batch_resolution_for_search_tile(source, markers), "batch position"),
        "search_map": (map_resolution, "search map"), "overview": (overview, "overview"),
        "tilt_series": (context.tilt_resolution_for_search_tile(source, markers), "tilt series"),
    }
    return {key: _jump(resolution, _linked_tooltip(kind, resolution, context),
                       search_tile_batch_arrival if key == "batch" else search_tile_arrival,
                       context, markers, source, tilt_series=markers.tilt_series,
                       batch_positions=markers.batch_positions,
                       clear_unmatched=key == "batch")
            for key, (resolution, kind) in resolutions.items()}


def _batch(source: BatchPosition, context: NavigationContext) -> dict[JumpKey, Jump]:
    markers = context.marker_context_for(source)
    map_resolution = context.search_map_resolution_for_batch_position(source, markers)
    overview = context.overview_resolution_for_batch_position(source, map_resolution.target, markers)
    resolutions: dict[JumpKey, tuple[NavigationResolution, str]] = {
        "search_map": (map_resolution, "search map"), "overview": (overview, "overview"),
    }
    result: dict[JumpKey, Jump] = {key: _jump(resolution, _linked_tooltip(kind, resolution, context),
                         batch_position_arrival, context, markers, source)
              for key, (resolution, kind) in resolutions.items()}
    exposure = context.tilt_resolution_for_exposure_marker(context.selected_marker, batch=source, marker_context=markers)
    resolution, tooltip = exposure.resolution, exposure.tooltip
    result["tilt_series"] = Jump(resolution, _tooltip(tooltip, resolution.target, context))
    return result


def _exposure_search(source: Overview | SearchMap, context: NavigationContext, markers: MarkerContext) -> Jump:
    selected = context.selected_marker
    if selected is None or selected.marker_type not in {MarkerType.EXPOSURE_AREA, MarkerType.CAMERA_FOV}:
        explanation = "Select an exposure area to open its search tile."
        return Jump(NavigationResolution(explanation=explanation, selection_needed=SelectionNeed.EXPOSURE_AREA),
                    explanation)
    resolution = context.search_tile_resolution_for_exposure_marker(selected)
    target = resolution.target if resolution.navigable else None
    # An arrival that matches no single exposure clears the tile's default
    # highlight, which would otherwise pick the first by area name (rule 6b).
    jump = _jump(resolution, _tooltip(resolution.explanation, target, context), exposure_search_arrival,
                 context, markers, selected, clear_unmatched=True)
    if resolution.provenance == EXPOSURE_SEARCH_SHARED_PROVENANCE:
        # The tile is another exposure's row: say so where the reviewer lands.
        jump = replace(jump, message=resolution.explanation)
    return jump


def _exposure_links(context: NavigationContext, markers: MarkerContext) -> dict[JumpKey, Jump]:
    selected = context.selected_marker
    exposure = context.tilt_resolution_for_exposure_marker(selected, marker_context=markers)
    tilt = Jump(exposure.resolution, _tooltip(exposure.tooltip, exposure.resolution.target, context))
    if selected is not None and selected.marker_type == MarkerType.BATCH_POSITION:
        # The batch the marker draws, with no exposure evidence: its first
        # exposure area, at fit. A batch-marker double-click runs this jump.
        resolution = context.resolve_action_target(selected.linked_object_id, entity_type=BatchPosition,
                                                   source=context.source)
        batch = _jump(resolution, _linked_tooltip("batch position", resolution, context),
                      batch_marker_batch_arrival, context, markers, selected, clear_unmatched=True)
    elif selected is None or selected.marker_type not in {MarkerType.EXPOSURE_AREA, MarkerType.CAMERA_FOV}:
        explanation = "Select a batch position or an exposure area to open its batch position."
        # The tooltip names the batch marker too; the shared reason line asks
        # for the exposure area, which every waiting jump can use.
        batch = Jump(NavigationResolution(explanation=explanation, selection_needed=SelectionNeed.EXPOSURE_AREA),
                     explanation)
    else:
        resolution = context.exposure_batch_resolution(selected)
        batch = _jump(resolution, _tooltip(resolution.explanation, resolution.target, context),
                      exposure_context_arrival, context, markers, selected,
                      batch=resolution.target, clear_unmatched=True)
    return {"batch": batch, "tilt_series": tilt}


def _overview(source: Overview, context: NavigationContext) -> dict[JumpKey, Jump]:
    markers = context.marker_context_for(source)
    return {"search": _exposure_search(source, context, markers), **_exposure_links(context, markers)}


def _map(source: SearchMap, context: NavigationContext) -> dict[JumpKey, Jump]:
    markers = context.marker_context_for(source)
    search = _exposure_search(source, context, markers)
    overview = resolve_search_map_overview(source, overviews=markers.overviews)
    selected = context.selected_marker
    if selected is not None and selected.marker_type in {MarkerType.EXPOSURE_AREA, MarkerType.CAMERA_FOV}:
        # A tie or a miss clears the Overview, as on route 8, so no older
        # selection stands in for the exposure (F1, Q-F1-1 b).
        jump = _jump(overview, _linked_tooltip("overview", overview, context),
                     exposure_context_arrival, context, markers, selected,
                     batch=context.batch_for_exposure_marker(selected), clear_unmatched=True)
    else:
        jump = _jump(overview, _linked_tooltip("overview", overview, context),
                     search_map_arrival, context, markers, source)
        jump = Jump(jump.resolution, jump.tooltip, jump.arrival, frame=False)
    return {"search": search, "overview": jump, **_exposure_links(context, markers)}


_STRATEGIES = {TiltSeries: _tilt, SearchTile: _tile, BatchPosition: _batch, Overview: _overview, SearchMap: _map}


def _stack_jumps(source: ProjectStack, workspace: Workspace) -> Mapping[JumpKey, Jump]:
    """Only the project's own tomograms: a project stack has no session links."""
    rows = workspace.tomograms_of_stack(source)
    if not rows:
        return MappingProxyType({})
    tooltip = f"Open the {'tomogram' if len(rows) == 1 else f'{len(rows)} tomograms'} of this tilt series in {source.source_name}"
    return MappingProxyType({"tomograms": Jump(NavigationResolution(explanation=tooltip), tooltip,
                                               reconstruction=ReconstructionJump(None, tuple(row.id for row in rows)))})


def plan_jumps(source: Any, workspace: Workspace, scope: Scope, selected_marker: ImageMarker | None,
               *, failed_tilt_ids: frozenset[str] | None = None,
               marker_provider: Callable[..., list[ImageMarker]] = markers_for_object) -> Mapping[JumpKey, Jump]:
    """Resolve the same actions for buttons and clicks without changing the workspace.

    The caller supplies the active scope and selected marker. A transient plan
    retains entities only for this interaction; it is never stored in history.
    """
    if isinstance(source, ProjectStack):
        return _stack_jumps(source, workspace)
    strategy = next((_STRATEGIES[cls] for cls in type(source).__mro__ if cls in _STRATEGIES), None)
    if strategy is None:
        return MappingProxyType({})
    if failed_tilt_ids is None:
        failed_tilt_ids = frozenset(
            tilt_id
            for tilt_id, value in workspace.tilt_validations.for_series(workspace.entities(EntityKind.TILT_SERIES)).items()
            if value.status == ValidationStatus.FAILED
        )
    context = NavigationContext(workspace, scope, source, selected_marker, failed_tilt_ids, marker_provider)
    jumps = strategy(source, context)
    if isinstance(source, TiltSeries) or "tilt_series" in jumps:
        tilt = jumps.get("tilt_series")
        parent = source if isinstance(source, TiltSeries) else tilt.resolution.target if tilt else None
        if isinstance(parent, TiltSeries):
            rows = workspace.tomogram_placement.for_parents((parent,))
            count = "the verified tomogram" if len(rows) == 1 else f"{len(rows)} verified tomograms"
            explanation = (f"Open {count} for this tilt series"
                           if rows else "No verified tomograms for this tilt series")
            jumps["tomograms"] = Jump(
                NavigationResolution(explanation=explanation), explanation,
                reconstruction=ReconstructionJump(entity_key_text(parent), tuple(row.id for row in rows)),
            )
        elif tilt is not None:
            jumps["tomograms"] = Jump(tilt.resolution, tilt.tooltip)
    atlas = context.atlas_resolution_for(source)
    atlas_jump = Jump(atlas, _tooltip(atlas.explanation, atlas.target, context),
                      atlas_arrival=lambda: tuple(context.atlas_region_of_interest(source)))
    return MappingProxyType({"atlas": atlas_jump, **jumps})

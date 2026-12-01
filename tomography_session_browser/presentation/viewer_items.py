"""Qt-free text for viewer titles, chips, summaries and fallback status.

Each entity type's texts are one ``_ItemKind`` in ``_KINDS``; the public
functions look a value's kind up once instead of each testing every type.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from operator import attrgetter
from typing import Any
from tomography_session_browser.domain.display_names import NOT_RECORDED, count_phrase, format_overview_display_name
from tomography_session_browser.domain.models import (
    Atlas,
    BatchPosition,
    Overview,
    SearchMap,
    SearchTile,
    TiltSeries,
)
from tomography_session_browser.domain.project_stack import ProjectStack
from tomography_session_browser.domain.status import RowStatus, parse_recorded_status
from tomography_session_browser.presentation.empty_states import EmptyState, image_missing_state
from tomography_session_browser.presentation.formatting import angle_range_text, format_tilt_angle
from tomography_session_browser.services.entity_links import planned_exposures_for_batch_position


class FactFace(StrEnum):
    """How a header fact reads: a measured readout (mono) or a count (the UI face)."""

    READOUT = "readout"
    COUNT = "count"


@dataclass(frozen=True, slots=True)
class HeaderFact:
    """The one fact a viewer header shows after the title (R10).

    A fact that the list row or Context already gives is not repeated here.
    """

    text: str
    face: FactFace = FactFace.READOUT


def missing_image_state(value: Any) -> EmptyState | None:
    """The page for an item whose image file is not there, where that has a form of its own.

    Today that is an atlas: its record is there, and the folder it was read
    from has no mosaic. ``None`` for anything else, whose page is the general
    "no preview" one.
    """

    if isinstance(value, Atlas) and _atlas_status(value) == RowStatus.MISSING:
        return image_missing_state(
            explanation="Atlas metadata exists, but no Atlas_*.jpg or Atlas_*.mrc was found in the sample folder.",
            path=str(value.folder) if value.folder is not None else "",
        )
    return None


def panel_title_for_items(items: list[Any]) -> str:
    if not items:
        return "Items"
    kind = _kind(items[0])
    return kind.plural if kind is not None else "ITEMS"


def singular_title_for_items(items: list[Any]) -> str:
    """``"ATLAS"`` for a list of atlases: what one row of the list is."""

    kind = _kind(items[0]) if items else None
    return kind.singular if kind is not None else panel_title_for_items(items)


def title_for_item(value: Any) -> str:
    kind = _kind(value)
    return kind.title(value) if kind is not None else str(value)


def header_fact_for_item(value: Any) -> HeaderFact | None:
    """The header's one fact, or ``None`` (D9 V2.1, rule R10).

    The header has no status: the list row's badge says it, and the one-row
    selector when the list is collapsed (list column D1, Q2). The fact is one
    the row, the frame ruler and Context do not carry: a tilt series' single
    frame or unknown range (a known range is theirs, T15), a project stack's
    range or frame count, and a batch position's tilt series count when it
    differs from the plan. An overview, search map, search tile or atlas has
    no fact.
    """

    kind = _kind(value)
    return kind.fact(value) if kind is not None else None


def summary_for_item(value: Any) -> str:
    kind = _kind(value)
    return kind.summary(value) if kind is not None else ""


def note_for_item(value: Any) -> str:
    """A few words at the end of a row that has no status."""

    kind = _kind(value)
    return kind.note(value) if kind is not None else ""


def has_overlays(value: Any) -> bool:
    """Whether an item's image can have markers: all but a project stack's can."""

    kind = _kind(value)
    return kind is None or kind.overlays


def has_list_status(value: Any) -> bool:
    """Whether an item's row has a list status: all but a project stack's have one."""

    kind = _kind(value)
    return kind is None or kind.list_status


def heading_kind_for_item(value: Any) -> str:
    """The Context heading's kind for an item, or "" for the tab's own kind."""

    kind = _kind(value)
    return kind.heading if kind is not None else ""


def item_kind_name(value: Any) -> str:
    """What one item is, for the Context heading ("Batch position"), or "" for a scope or an unknown value."""

    kind = _kind(value)
    return (kind.heading or kind.singular.capitalize()) if kind is not None else ""


def export_prefix_for_item(value: Any) -> str:
    """The words before an exported image's name, or ""."""

    kind = _kind(value)
    return kind.export_prefix(value) if kind is not None else ""


def status_label_for_item(value: Any) -> str:
    kind = _kind(value)
    return kind.status(value) if kind is not None else ""


#: A tilt series' header fact when its range was not recorded.
TILT_RANGE_UNKNOWN = "range unknown"


# --- each type's texts --------------------------------------------------------


def _no_text(_value: Any) -> str:
    return ""


def _no_fact(_value: Any) -> HeaderFact | None:
    return None


@dataclass(frozen=True, slots=True)
class _ItemKind:
    """How one entity type reads in a viewer tab."""

    #: The list's title, and what one row of it is.
    plural: str
    singular: str
    title: Callable[[Any], str]
    summary: Callable[[Any], str] = _no_text
    fact: Callable[[Any], HeaderFact | None] = _no_fact
    #: The status a row shows when the tab has no status provider.
    status: Callable[[Any], str] = _no_text
    #: The words at the end of a row that has no status.
    note: Callable[[Any], str] = _no_text
    #: Whether its image can have markers, so the Overlays control applies.
    overlays: bool = True
    #: Whether its row has a list status. A project's stack has none: no session says what was planned for it.
    list_status: bool = True
    #: The Context heading's kind when it is not the tab's own.
    heading: str = ""
    #: The words before an exported image's name, so it is not taken for the session's picture.
    export_prefix: Callable[[Any], str] = _no_text


def _atlas_status(value: Atlas) -> str:
    image_path = value.image_path
    if image_path is None:
        return RowStatus.MISSING
    try:
        return RowStatus.AVAILABLE if image_path.exists() else RowStatus.MISSING
    except OSError:
        return RowStatus.MISSING


def _overview_summary(value: Overview) -> str:
    return count_phrase(len(value.linked_search_map_ids), "linked search map")


def _search_map_summary(value: SearchMap) -> str:
    tile_count = len({path.stem for path in value.tile_paths})
    return f"{count_phrase(tile_count, 'tile')} · {count_phrase(len(value.linked_batch_position_ids), 'batch position')}"


def _search_map_status(value: SearchMap) -> str:
    return RowStatus.DONE if value.tile_paths else "empty"


def _search_tile_summary(value: SearchTile) -> str:
    parts = []
    if value.search_map_name:
        parts.append(value.search_map_name)
    if value.batch_position_name:
        parts.append(value.batch_position_name)
    if value.linked_tilt_series_ids:
        parts.append(count_phrase(len(value.linked_tilt_series_ids), "tilt series", "tilt series"))
    return " · ".join(parts)


def _search_tile_status(value: SearchTile) -> str:
    return RowStatus.DONE if value.image_path is not None else RowStatus.MISSING


def _batch_summary(value: BatchPosition) -> str:
    status = value.status or NOT_RECORDED
    return f"{status} · {count_phrase(len(value.linked_tilt_series_ids), 'linked tilt series', 'linked tilt series')}"


def _batch_fact(value: BatchPosition) -> HeaderFact | None:
    # The recorded parser status is in the context panel and the shared row
    # status is on the list row. The one fact is a deviation: a tilt series
    # count that differs from the plan.
    linked = len(value.linked_tilt_series_ids)
    if linked and linked != planned_exposures_for_batch_position(value):
        return HeaderFact(f"{linked} tilt series", FactFace.COUNT)
    return None


def _batch_status(value: BatchPosition) -> str:
    # Without a status provider a batch shows its recorded word, read by
    # the one parse; "fail" and "queued" are this fallback's own words.
    recorded = parse_recorded_status(value.status)
    if recorded == RowStatus.DONE:
        return RowStatus.DONE
    if recorded == RowStatus.FAILED:
        return "fail"
    if recorded == RowStatus.PENDING:
        return "queued"
    return (value.status or "").strip().lower()


def _tilt_summary(value: TiltSeries) -> str:
    tilt_count = value.tilt_count or len(value.sections)
    frames = count_phrase(tilt_count, "frame") if tilt_count else "unknown frames"
    return f"{frames} · {angle_range_text(value.tilt_range) if value.tilt_range else TILT_RANGE_UNKNOWN}"


def _tilt_fact(value: TiltSeries) -> HeaderFact | None:
    """Only what the frame ruler cannot show (T15): one frame, or a range that is not known.

    A known range is not repeated here: the ruler's end numbers are its axis,
    and Context's Validation gives it with the step ("Observed range").
    """

    frames = value.tilt_count or len(value.sections)
    if frames == 1:
        # One frame has no range: it would read as measured ("-0.02° to
        # -0.02°"). Say what it is, truthfully.
        angle = value.tilt_range[0] if value.tilt_range else None
        return HeaderFact(f"single frame at {format_tilt_angle(angle)}" if angle is not None else "single frame")
    if value.tilt_range is None:
        return HeaderFact(TILT_RANGE_UNKNOWN)
    return None


def _tilt_status(value: TiltSeries) -> str:
    if value.mrc_path is None or not value.mrc_path.exists():
        return RowStatus.MISSING
    return RowStatus.AVAILABLE


def _stack_note(value: ProjectStack) -> str:
    return "" if value.has_angles else "No angles"


def _stack_fact(value: ProjectStack) -> HeaderFact:
    angles = value.angles
    if not angles:
        return HeaderFact(count_phrase(value.frame_count, "frame"))
    return HeaderFact(angle_range_text((min(angles), max(angles))))


_KINDS: dict[type, _ItemKind] = {
    # An atlas's row summary is its prepared contact-sheet context, not this.
    Atlas: _ItemKind("ATLASES", "ATLAS", lambda value: "Atlas", status=_atlas_status),
    Overview: _ItemKind("OVERVIEWS", "OVERVIEW", lambda value: format_overview_display_name(value.name),
                        summary=_overview_summary),
    SearchMap: _ItemKind("SEARCH MAPS", "SEARCH MAP", attrgetter("name"),
                         summary=_search_map_summary, status=_search_map_status),
    SearchTile: _ItemKind("SEARCH TILES", "SEARCH TILE", attrgetter("name"),
                          summary=_search_tile_summary, status=_search_tile_status),
    BatchPosition: _ItemKind("BATCH POSITIONS", "BATCH POSITION", lambda value: value.name or value.id,
                             summary=_batch_summary, fact=_batch_fact, status=_batch_status),
    TiltSeries: _ItemKind("TILT SERIES", "TILT SERIES", attrgetter("name"),
                          summary=_tilt_summary, fact=_tilt_fact, status=_tilt_status),
    ProjectStack: _ItemKind("TILT SERIES", "TILT SERIES", attrgetter("name"), fact=_stack_fact, note=_stack_note,
                               overlays=False, list_status=False, heading="Project stack",
                               export_prefix=attrgetter("source_name")),
}


def _kind(value: Any) -> _ItemKind | None:
    return next((_KINDS[cls] for cls in type(value).__mro__ if cls in _KINDS), None)

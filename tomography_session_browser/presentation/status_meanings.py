"""Explanatory copy beside the app's three distinct typed status vocabularies."""
from tomography_session_browser.domain.display_names import count_phrase
from tomography_session_browser.domain.status import AtlasMarkerStatus, RowStatus, ValidationStatus, parse_recorded_status
from tomography_session_browser.services.atlas_lod import UNLINKED_FAILED_KEY, UNRESOLVED_LINK_KEY
from tomography_session_browser.services.tilt_series_validation import HARD_FAILURE_THRESHOLD

VALIDATION_MEANINGS: dict[ValidationStatus, str] = {
    ValidationStatus.COMPLETE: "At least the expected number of frames is present. A truncated or unreadable stack does not receive a Complete verdict.",
    ValidationStatus.INCOMPLETE: "Some expected frames are missing, or the available stack is truncated.",
    ValidationStatus.FAILED: f"No frames, or fewer than {count_phrase(HARD_FAILURE_THRESHOLD, 'frame')}, are present.",
    ValidationStatus.UNKNOWN: "An expected count cannot be established, or an unreadable stack leaves the verdict unknown. Read the series' validation explanation for its evidence.",
}

ROW_MEANINGS: dict[RowStatus, str] = {
    RowStatus.DONE: "The evidence for this item shows complete acquisition.",
    RowStatus.PARTIAL: "Acquisition is partial. Read the item's summary for the evidence.",
    RowStatus.INCOMPLETE: "Some acquisition or evidence that this item needs is not present.",
    RowStatus.FAILED: "Acquisition failed for this item.",
    RowStatus.MISSING: "A file that this item needs is not on disk.",
    RowStatus.UNKNOWN: "The evidence does not show an acquisition status.",
    RowStatus.PENDING: "The acquisition is planned but is not recorded as done.",
    RowStatus.AVAILABLE: "The atlas mosaic is on disk.",
    RowStatus.WITH_ACQUISITIONS: "Acquisitions from this item are recorded.",
    RowStatus.NO_ACQUISITIONS: "No acquisitions from this item are recorded.",
}



def row_status_meaning(status: str) -> str:
    """Help's meaning of a list row's status, read by type (P13 T23).

    ``status`` is the row's typed ``RowStatus``, or the word a row with no
    status provider shows as recorded, which reads as the status it parses
    to. A word with no ``RowStatus`` gives "". The one-row selector's status
    pill shows this, so the pill and Help say the same thing.
    """

    try:
        typed: RowStatus | None = RowStatus((status or "").strip().lower())
    except ValueError:
        typed = parse_recorded_status(status)
    return ROW_MEANINGS.get(typed, "") if typed is not None else ""


ATLAS_MARKER_MEANINGS: dict[AtlasMarkerStatus, str] = {
    AtlasMarkerStatus.COLLECTED: "The batch-position marker represents completed acquisition.",
    AtlasMarkerStatus.QUEUED: "A queued or not-yet-acquired batch position.",
    AtlasMarkerStatus.PARTIAL: "The batch position's acquisition is partial.",
    AtlasMarkerStatus.UNATTRIBUTED: "The batch position has no unique destination. You cannot open it from the Atlas.",
    AtlasMarkerStatus.FAILED: "The batch position has failed acquisition. A dashed ring shows a failed tilt series that has no confident batch-position link.",
}

#: The Atlas glyph keys (``services.atlas_lod.atlas_glyph_key``) as a legend or card names them.
ATLAS_GLYPH_LABELS: dict[str, str] = {
    "collected": "Collected",
    "partial": "Partial",
    "queued": "Queued",
    "failed": "Failed",
    UNLINKED_FAILED_KEY: "Failed, no batch link",
    UNRESOLVED_LINK_KEY: "Unresolved link",
}

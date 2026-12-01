"""How many frames the tilt viewer shows for an item (P9.3, 28 Nov 2026).

The loader and the scrubber both read this, so the default frame is chosen
on the axis that is shown (CC3). The scientific counts keep their own rules:
validation (``tilt_series_validation.actual_tilt_count``), the dashboard's
per-image metadata, and the angle service, whose count decides how angles
are assigned.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from tomography_session_browser.domain.models import TiltSeries


def recorded_frame_count(value: Any) -> int:
    """A series' recorded count: a positive ``number_of_frames``, else its sections; 0 for any other kind."""

    if not isinstance(value, TiltSeries):
        return 0
    if isinstance(value.number_of_frames, int) and value.number_of_frames > 0:
        return value.number_of_frames
    return len(value.sections)


def display_frame_count(value: Any, path: Path | None) -> int:
    """The frames of the stack on screen: the header's ``nz`` when that header
    is for ``path``, else the recorded count.

    A header read from another file says nothing about the one shown.
    """

    metadata = getattr(value, "mrc_metadata", None)
    if metadata is not None and metadata.path == path and metadata.nz:
        return int(metadata.nz)
    return recorded_frame_count(value)

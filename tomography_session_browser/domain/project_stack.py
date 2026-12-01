"""A tilt stack that a processing project holds. It is never a ``TiltSeries``.

It belongs to its ``ProcessingSource``, so it is in no session, count, status,
validation, marker or report.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from tomography_session_browser.domain.acquisition import AcquisitionEvidence
from tomography_session_browser.domain.models import MrcMetadata

#: What gave a frame its angle. Any other source is the angle file's own name.
MDOC_ANGLE = "MDOC"
WARP_ANGLE = "Warp angle"


class StackChoice(StrEnum):
    """What the Tilt series tab shows for a project whose stacks match a session (kept by project, never in it).

    With no choice, it shows the session.
    """

    SESSION = "session"
    #: The session's series, and the project's stacks of the same series.
    KEEP = "keep"


@dataclass(frozen=True, slots=True)
class StackFrame:
    """One section: the movie that a record names for it, and its angle. Each may be absent."""

    movie: str = ""
    angle: float | None = None
    angle_source: str = ""


@dataclass(frozen=True, slots=True)
class FrameTable:
    """What a project records about its stack's sections: one frame for each section, or none.

    ``views`` is how many views the record lists, with those that the project
    left out. ``reason`` says why there are no frames, or, with frames, which
    record was not used for their angles. ``files`` are the records that were
    used, each with its label.
    """

    frames: tuple[StackFrame, ...] = ()
    views: int | None = None
    reason: str = ""
    files: tuple[tuple[str, Path], ...] = ()


@dataclass(frozen=True, slots=True)
class ProjectStack:
    """The stack that a project aligned, found in the project's own records."""

    id: str
    source_id: str
    #: The project folder's name, which an exported image is labelled with.
    source_name: str
    series: str
    mrc_path: Path
    mrc_metadata: MrcMetadata
    table: FrameTable = FrameTable()
    #: For matching to a session only, when the project has no tomogram of the series.
    acquisition: AcquisitionEvidence = AcquisitionEvidence()

    @property
    def name(self) -> str:
        return self.series

    @property
    def frame_count(self) -> int:
        return self.mrc_metadata.nz or 0

    @property
    def left_out(self) -> int:
        """How many recorded views are not in the stack."""
        return (self.table.views or 0) - len(self.table.frames) if self.table.frames and self.table.views else 0

    @property
    def angles(self) -> tuple[float, ...]:
        """Every frame's angle, or () when one is absent or they have different sources.

        Two sources can record opposite signs, so a range or a step over both
        would mean nothing.
        """
        frames = self.table.frames
        values = tuple(frame.angle for frame in frames if frame.angle is not None)
        one_source = len({frame.angle_source for frame in frames}) == 1
        return values if one_source and len(values) == len(frames) else ()

    @property
    def has_angles(self) -> bool:
        return any(frame.angle is not None for frame in self.table.frames)

    def frame(self, index: int) -> StackFrame:
        frames = self.table.frames
        return frames[index] if 0 <= index < len(frames) else StackFrame()

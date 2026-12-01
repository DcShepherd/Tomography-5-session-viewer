"""The frame a tilt viewer displays, as Context says it (P9.5, CC2, 28 Nov 2026).

A tilt series and a project stack read one ``FrameAxis``, the one the
readout, the ruler and the default frame read, so Context cannot name
another angle or source for a frame.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any, NamedTuple

from tomography_session_browser.domain.display_names import NOT_RECORDED
from tomography_session_browser.domain.models import TiltSeries
from tomography_session_browser.domain.project_stack import ProjectStack
from tomography_session_browser.presentation.frame_axis import FrameAxis


class ShownFrame(NamedTuple):
    """A stack frame on screen, and the axis of its stack."""

    axis: FrameAxis
    index: int


#: The frame block: a frame on screen, the scrubber's sentence when none is, or nothing.
DisplayedFrame = ShownFrame | str | None


def displayed_frame_lines(
    axis: FrameAxis, index: int, *, before: Sequence[str] = (), after: Sequence[str] = (), missing_angle: str = "",
) -> list[str]:
    """The "Displayed frame" block for frame ``index`` of ``axis``.

    A frame with an angle gives the angle and its source. A frame without
    one gives ``missing_angle`` (why it has none) when the kind can say,
    and else the source alone.
    """

    lines = ["Displayed frame:", f"  Frame: {index + 1} of {axis.count}", *before]
    angle = axis.angle_text(index)
    if angle:
        lines += [f"  Tilt angle: {angle}", f"  Angle source: {axis.angle_source_of(index)}"]
    elif missing_angle:
        lines.append(f"  Tilt angle: {missing_angle}")
    else:
        lines.append(f"  Angle source: {axis.angle_source_of(index)}")
    return [*lines, *after]


def series_frame_lines(series: TiltSeries, frame: DisplayedFrame) -> list[str]:
    """A session series' frame block: the frame, then its beam shift when the header records one."""

    if not isinstance(frame, ShownFrame):
        return [frame] if frame else []
    beam_shift = _beam_shift(series, frame.index)
    return displayed_frame_lines(frame.axis, frame.index, after=[f"  Beam shift X/Y: {beam_shift}"] if beam_shift else [])


def stack_frame_lines(stack: ProjectStack, frame: DisplayedFrame) -> list[str]:
    """A project stack's frame block: the frame, its movie, and why an angle is absent."""

    if not isinstance(frame, ShownFrame):
        return [frame] if frame else []
    movie = stack.frame(frame.index).movie
    return displayed_frame_lines(frame.axis, frame.index, before=[f"  Movie: {movie}"] if movie else [],
                                 missing_angle="Not recorded" if stack.table.frames else "Not matched")


def _beam_shift(series: TiltSeries, index: int) -> str | None:
    metadata = series.mrc_metadata
    if metadata is None or not 0 <= index < len(metadata.frame_metadata):
        return None
    values = metadata.frame_metadata[index]
    return _pair(values.get("beam_shift_x"), values.get("beam_shift_y")) if isinstance(values, dict) else None


def _pair(left: Any, right: Any) -> str | None:
    if left is None and right is None:
        return None
    return f"{left if left is not None else NOT_RECORDED} / {right if right is not None else NOT_RECORDED}"

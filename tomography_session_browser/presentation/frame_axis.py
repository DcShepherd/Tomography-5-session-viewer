"""The frames of one stack as a ruler, and what its viewer says of them. No Qt.

The default frame, the readout, the pointer's tip, the ruler and Context all
read one ``FrameAxis``, so they cannot name different angles for a frame.
"""
from __future__ import annotations

from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import dataclass
import math
from typing import Any

from tomography_session_browser.domain.models import TiltSeries
from tomography_session_browser.domain.project_stack import ProjectStack
from tomography_session_browser.domain.units import DEGREE
from tomography_session_browser.domain.display_names import NOT_RECORDED
from tomography_session_browser.presentation.formatting import UNKNOWN, format_tilt_angle
from tomography_session_browser.services.tilt_angle_service import (
    explicit_stack_order_tilt_angles,
    has_recorded_tilt_angles,
)

#: Ticks painted closer together than this thin out.
MIN_TICK_GAP_PX = 4.0
#: The room kept between two numbers on the ruler.
NUMBER_GAP_PX = 10.0

ANGLE_STEPS = (30, 10, 5)
MAX_INNER_FRAME_NUMBERS = 5
NO_FRAME = "—"
PREVIEW = "JPEG preview"
PREVIEW_SENTENCE = "JPEG preview · frame unknown"
NO_FRAME_SENTENCE = "No stack frame displayed"


@dataclass(frozen=True, slots=True)
class ScaleMark:
    """A number under the ruler. ``zero`` is 0° on the scale: it has a tall mark, and it is not a frame."""

    position: float
    text: str
    zero: bool = False


@dataclass(frozen=True, slots=True)
class FrameAxis:
    """Where each frame sits from 0 (left) to 1, and what it is called.

    ``positions`` is empty when there is no ruler (fewer than two frames).
    ``marks`` are in the order in which they are kept when room is short.
    """

    count: int
    positions: tuple[float, ...] = ()
    marks: tuple[ScaleMark, ...] = ()
    angle_texts: tuple[str, ...] = ()
    angle_source: str = "unavailable"
    #: The frame that a row opens on: the one nearest 0°, or the middle one.
    default_frame: int = 0
    #: Each frame's own angle source, when the frames do not share one (a project stack).
    angle_sources: tuple[str, ...] = ()

    def angle_text(self, index: int) -> str:
        return self.angle_texts[index] if 0 <= index < len(self.angle_texts) else ""

    def angle_source_of(self, index: int) -> str:
        """Where frame ``index``'s angle comes from: its own source, or the stack's."""
        return self.angle_sources[index] if 0 <= index < len(self.angle_sources) else self.angle_source

    def readout(self, index: int) -> str:
        angle = self.angle_text(index)
        return f"{index + 1} / {self.count}" + (f" · {angle}" if angle else "")

    @property
    def widest_readout(self) -> str:
        """The longest text that the readout can need beside the ruler (it is monospaced)."""

        return max((*(self.readout(index) for index in range(self.count)), PREVIEW), key=len)


@dataclass(frozen=True, slots=True)
class FrameView:
    """What the viewer shows of a stack now: the requested frame, and what is on screen."""

    axis: FrameAxis
    requested: int = 0
    #: The stack frame on screen, or None.
    shown: int | None = None
    #: A JPEG is on screen. Its frame is not known.
    preview: bool = False
    #: The requested frame is being decoded.
    loading: bool = False
    #: The frames can be selected, so the ruler shows.
    ruler: bool = False

    @property
    def settled(self) -> bool:
        """The requested frame is the frame on screen: the handle is a disc, not a ring."""

        return self.shown == self.requested

    @property
    def bar(self) -> int | None:
        """The frame that the bar marks: the one on screen, when it is not the requested one."""

        return None if self.settled else self.shown

    @property
    def readout(self) -> str:
        if self.shown is not None:
            return self.axis.readout(self.shown)
        if self.preview:
            return PREVIEW if self.ruler else PREVIEW_SENTENCE
        if self.ruler:
            return f"{NO_FRAME} / {self.axis.count}"
        return NO_FRAME if self.loading else NO_FRAME_SENTENCE

    @property
    def displayed(self) -> str:
        """What is on screen, without what loads: the part of the sentence that Context repeats."""

        if self.shown is not None:
            angle = self.axis.angle_text(self.shown)
            return f"Displayed frame {self.shown + 1} of {self.axis.count}" + (f" · {angle}" if angle else "")
        return PREVIEW_SENTENCE if self.preview else NO_FRAME_SENTENCE

    @property
    def sentence(self) -> str:
        loading = f"\nLoading frame {self.requested + 1} of {self.axis.count}" if self.loading else ""
        return self.displayed + loading

    @property
    def description(self) -> str:
        """The sentence on one line, for tooltips and accessible descriptions."""

        return self.sentence.replace("\n", "; ")


def frame_axis(value: Any, count: int) -> FrameAxis:
    """The axis of ``value``'s stack of ``count`` frames. It can read an angle file, so build it once."""

    angles, texts, source, sources = recorded_angles(value, count)
    matched = len(angles) == count
    default = min(range(count), key=lambda index: abs(angles[index])) if matched and count > 0 else count // 2
    if count < 2:
        return FrameAxis(count, angle_texts=texts, angle_source=source, default_frame=max(0, default), angle_sources=sources)
    if matched and in_angle_order(angles):
        positions, marks = angle_scale(angles)
    else:
        # An angle scale would guess an angle, or put a frame to the left of the one before it.
        positions, marks = frame_scale(count)
    return FrameAxis(count, positions, marks, texts, source, default, sources)


def recorded_angles(value: Any, count: int) -> tuple[tuple[float, ...], tuple[str, ...], str, tuple[str, ...]]:
    """The angle of each frame, the text of each frame's angle, the source, and each frame's own source.

    A project stack whose angles have different sources has texts and no angles;
    each of its frames names its own source.
    """

    if isinstance(value, ProjectStack):
        frames = value.table.frames
        texts = tuple("" if frame.angle is None else format_tilt_angle(frame.angle) for frame in frames)
        return value.angles, texts, "unavailable", tuple(frame.angle_source for frame in frames)
    if not isinstance(value, TiltSeries):
        return (), (), "unavailable", ()
    info = explicit_stack_order_tilt_angles(value, count) if count > 0 else None
    # A stack whose length is not the recorded one keeps its frames' recorded angles.
    info = info or explicit_stack_order_tilt_angles(value)
    if info is None:
        # T12: no angles in the files, or angles the app cannot use.
        return (), (), UNKNOWN if has_recorded_tilt_angles(value) else NOT_RECORDED, ()
    angles, source = info
    return tuple(float(angle) for angle in angles), tuple(format_tilt_angle(float(angle)) for angle in angles), source, ()


def in_angle_order(angles: Sequence[float]) -> bool:
    """Strictly rising or strictly falling, so that Right is always the next frame."""

    if len(angles) < 2 or not all(math.isfinite(angle) for angle in angles):
        return False
    steps = [after - before for before, after in zip(angles, angles[1:])]
    return all(step > 0 for step in steps) or all(step < 0 for step in steps)


def angle_scale(angles: Sequence[float]) -> tuple[tuple[float, ...], tuple[ScaleMark, ...]]:
    first, last = angles[0], angles[-1]

    def at(angle: float) -> float:
        return (angle - first) / (last - first)

    low, high = min(first, last), max(first, last)
    ends = (ScaleMark(0.0, format_tilt_angle(first)), ScaleMark(1.0, format_tilt_angle(last)))
    zero = (ScaleMark(at(0.0), f"0{DEGREE}", zero=True),) if low <= 0 <= high else ()
    inner = tuple(ScaleMark(at(angle), format_tilt_angle(angle)) for angle in round_angles(low, high) if angle)
    return tuple(at(angle) for angle in angles), (*ends, *zero, *inner)


def round_angles(low: float, high: float) -> list[float]:
    """Multiples of 30 inside the range. With fewer than two, multiples of 10, then 5."""

    inside: list[float] = []
    for step in ANGLE_STEPS:
        inside = [float(n * step) for n in range(math.floor(low / step), math.ceil(high / step) + 1)
                  if low < n * step < high]
        if len(inside) >= 2:
            break
    return inside


def frame_scale(count: int) -> tuple[tuple[float, ...], tuple[ScaleMark, ...]]:
    def at(number: int) -> float:
        return (number - 1) / (count - 1)

    numbers = (1, count, *inner_frame_numbers(count))
    return tuple(at(n) for n in range(1, count + 1)), tuple(ScaleMark(at(n), str(n)) for n in numbers)


def inner_frame_numbers(count: int) -> list[int]:
    """Multiples of 10, 20, 50, 100 and so on, with at most five inside."""

    scale = 10
    while True:
        for step in (scale, 2 * scale, 5 * scale):
            numbers = list(range(step, count, step))
            if len(numbers) <= MAX_INNER_FRAME_NUMBERS:
                return numbers
        scale *= 10


# ------------------------------------------------------------------ with widths


def thinned(xs: Sequence[float], gap: float = MIN_TICK_GAP_PX) -> list[int]:
    """The frames whose ticks are painted: every n-th from both ends, none closer than ``gap``.

    Both ends stay. It is the least distance that decides, so uneven angles
    thin out together and what is left keeps the shape of the stack.
    """

    last = len(xs) - 1
    for step in range(1, last):
        left = list(range(0, last // 2 + 1, step))
        right = [index for index in range(last, last // 2, -step) if index - left[-1] >= step]
        kept = left + right[::-1]
        if all(xs[b] - xs[a] >= gap for a, b in zip(kept, kept[1:])):
            return kept
    return [0, last] if last > 0 else list(range(len(xs)))


def nearest_frame(xs: Sequence[float], x: float) -> int:
    """The frame whose tick is nearest to ``x``. The lower frame wins a tie."""

    after = bisect_left(xs, x)
    if after <= 0:
        return 0
    if after >= len(xs):
        return len(xs) - 1
    return after - 1 if x - xs[after - 1] <= xs[after] - x else after


def numbers_that_fit(
    marks: Sequence[ScaleMark], xs: Sequence[float], widths: Sequence[float], gap: float = NUMBER_GAP_PX,
) -> list[int]:
    """Which marks keep their number: in the order given, each one that has room beside those kept."""

    kept: list[int] = []
    for index in range(len(marks)):
        if all(abs(xs[index] - xs[other]) >= (widths[index] + widths[other]) / 2 + gap for other in kept):
            kept.append(index)
    return kept

"""Which stack frame is asked for, and which running decode still helps. No Qt."""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class FrameRequest:
    """One frame of one stack at one size. ``request_id`` tells apart two requests for the same frame."""

    request_id: int
    path: Path
    index: int
    max_size: int

    @property
    def key(self) -> tuple[Path, int, int]:
        """The decoder's key: two requests with the same key show the same pixels."""

        return self.path, self.index, self.max_size


def on_the_way(request: FrameRequest, *, wanted: FrameRequest, displayed_index: int | None) -> bool:
    """Whether showing ``request`` moves the canvas towards ``wanted``.

    Only a frame strictly between the displayed frame and the wanted one does,
    so a reversal never shows a frame that the reviewer has turned away from.
    With no frame displayed, any frame of the stack is better than none.
    """

    if (request.path, request.max_size) != (wanted.path, wanted.max_size):
        return False
    if request.index == wanted.index or displayed_index is None:
        return True
    low, high = sorted((displayed_index, wanted.index))
    return low < request.index < high

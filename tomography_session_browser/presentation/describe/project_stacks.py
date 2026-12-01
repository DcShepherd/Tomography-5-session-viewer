"""What the context panel says about a processing project's tilt stack."""
from __future__ import annotations

from collections.abc import Sequence

from tomography_session_browser.domain.project_stack import WARP_ANGLE, ProjectStack
from tomography_session_browser.presentation.describe.metadata import increment_text
from tomography_session_browser.presentation.describe.sections import emit_section
from tomography_session_browser.presentation.stack_choice import SERIES_SECTION, series_lines
from tomography_session_browser.presentation.workspace import Workspace

WARP_ANGLE_SIGN = "Warp can record the opposite sign. The app does not change it."


def project_stack_text(stack: ProjectStack, workspace: Workspace, frame_lines: Sequence[str] = ()) -> str:
    """The stack's records, then (``frame_lines``) its displayed frame, then what limits its angles."""
    source = workspace.processing_source(stack.source_id)
    metadata, table = stack.mrc_metadata, stack.table
    blocks: list[str] = [f"Project stack: {stack.name}"]
    emit_section(blocks, "Source", [f"Project: {stack.source_name}", *([f"Pipeline: {source.display_pipeline}"] if source else [])])
    emit_section(blocks, SERIES_SECTION, series_lines(stack, workspace))
    rows = [f"Frames: {stack.frame_count}"]
    if stack.left_out:
        rows.append(f"Frames left out by Warp: {stack.left_out} of {table.views}")
    if stack.angles:
        rows.append(f"Tilt step: {increment_text(stack.angles)}")
    emit_section(blocks, "Stack", [*rows, f"Image size: {metadata.nx} × {metadata.ny}"])
    emit_section(blocks, "Files", [f"Stack: {stack.mrc_path}", *(f"{label}: {path}" for label, path in table.files)])
    if frame_lines:
        blocks += ["", *frame_lines]
    notes = [table.reason] if table.reason else []
    if any(frame.angle_source == WARP_ANGLE for frame in table.frames):
        notes.append(WARP_ANGLE_SIGN)
    if notes:
        blocks += [*([] if frame_lines else [""]), *(f"  {note}" if frame_lines else note for note in notes)]
    return "\n".join(blocks)

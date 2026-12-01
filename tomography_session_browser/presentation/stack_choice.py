"""What the app asks and says about a project whose tilt stacks match a loaded session.

The pop-up after a load, the line in the project's Context with its "Change"
menu, and the lines in the Context of a stack and of a session tilt series.
Text is short STE, as approved on the mockup boards (project stacks B2).
Display only: ``services.project_stacks`` has the matching rule.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from tomography_session_browser.domain.display_names import count_phrase, names_text
from tomography_session_browser.domain.identity import entity_key_text
from tomography_session_browser.domain.models import TiltSeries
from tomography_session_browser.domain.project_stack import ProjectStack, StackChoice
from tomography_session_browser.domain.tomograms import ProcessingSource
from tomography_session_browser.presentation.folder_type import SELECT_AGAIN, QuestionPrompt, SelectionChange
from tomography_session_browser.presentation.workspace import EntityKind, Workspace
from tomography_session_browser.services.tomogram_links import NO_EVIDENCE

NOT_LINKED = "No session tilt series is linked."
QUESTION_TITLE = "Select the project stack to show"
QUESTION_COLUMNS = ("Project stack", "Session", "Project")
QUESTION_NOTE = "Kept for this project. Change it in Context. The files do not change."
NOT_NOW = "Not now"
NOT_NOW_TIP = "Show the session only. The app asks again after a restart."
#: The pop-up's buttons, in the words of the Change menu (T10).
SESSION_ONLY = "Show session only"
SESSION_AND_PROJECT = "Show session and project"
#: The Context section of a session tilt series that names its projects' stacks.
STACK_SECTIONS = ("Project stack", "Project stacks")
#: The Context section of a project stack that names its session tilt series.
SERIES_SECTION = "Session tilt series"


@dataclass(frozen=True, slots=True)
class StackMatch:
    """A project with one or more stacks that have a session tilt series."""

    source_id: str
    path: Path
    #: The folder's name, as the lists show it.
    label: str
    #: Each matched series: its name, then the session's and the project's data.
    rows: tuple[tuple[str, str, str], ...]
    total: int
    #: The sessions that have the matched series, in load order.
    sessions: tuple[str, ...]
    choice: StackChoice | None

    @property
    def matched(self) -> int:
        return len(self.rows)

    @property
    def line(self) -> str:
        """"Tilt series: session only · your selection"."""
        shown = "session and project" if self.choice == StackChoice.KEEP else "session only"
        return f"Tilt series: {shown}{' · your selection' if self.choice is not None else ''}"

    @property
    def detail(self) -> str:
        """"8 of 8 project stacks match the session."."""
        noun = "project stack" if self.total == 1 else "project stacks"
        verb = "matches" if self.matched == 1 else "match"
        return f"{self.matched} of {self.total} {noun} {verb} the {'session' if len(self.sessions) == 1 else 'sessions'}."


def _data(frames: int | None, pixel_size: float | None) -> str:
    parts = [count_phrase(frames, "frame")] if frames else []
    return " · ".join([*parts, *([f"{pixel_size:g} Å"] if pixel_size else [])]) or "–"


def _row(stack: ProjectStack, series: TiltSeries) -> tuple[str, str, str]:
    count = series.tilt_count if series.tilt_count is not None else len(series.sections)
    return series.name, _data(count, series.pixel_size), _data(stack.frame_count, stack.mrc_metadata.voxel_size[0])


def stack_match(workspace: Workspace, source: ProcessingSource) -> StackMatch | None:
    """``source``'s matched stacks; ``None`` when no stack has a session tilt series."""

    pairs = [(stack, series) for stack in source.stacks if (series := workspace.series_of_stack(stack)) is not None]
    if not pairs:
        return None
    keys = {entity_key_text(series) for _stack, series in pairs}
    sessions = tuple(session.name for session in workspace.sessions
                     if any(entity_key_text(tilt) in keys for tilt in workspace.entities(EntityKind.TILT_SERIES, session)))
    return StackMatch(source.id, source.path, workspace.folder_label(source.id),
                      tuple(_row(stack, series) for stack, series in pairs), len(source.stacks), sessions,
                      workspace.stack_choices.get(source.id))


def open_questions(workspace: Workspace, dismissed: frozenset[str]) -> tuple[StackMatch, ...]:
    """The projects to ask about, in load order: matched, with no kept choice, and not closed in this run."""

    found = (stack_match(workspace, source) for source in workspace.processing_sources
             if source.id not in workspace.stack_choices and source.id not in dismissed)
    return tuple(match for match in found if match is not None)


def stack_prompt(match: StackMatch) -> QuestionPrompt:
    """The pop-up for one project."""

    has = f"{names_text(match.sessions)} {'has' if len(match.sessions) == 1 else 'have'}"
    if match.matched == match.total:
        same = count_phrase(match.total, "project stack", "project stacks") if match.total > 1 else "project stack"
        body = f"{has} the same {same}."
    else:
        rest = match.total - match.matched
        others = f"the other {rest}" if rest > 1 else "the other one"
        body = f"{has} {match.matched} of these {match.total} project stacks. The app always shows {others}."
    return QuestionPrompt(
        QUESTION_TITLE, match.path, body, QUESTION_COLUMNS, match.rows, tuple(name for name, _session, _project in match.rows),
        "Matched project stacks", QUESTION_NOTE,
        ((SESSION_ONLY, StackChoice.SESSION), (SESSION_AND_PROJECT, StackChoice.KEEP)), "tilt-series",
        skip=NOT_NOW, skip_tip=NOT_NOW_TIP)


def stack_changes(choice: StackChoice | None) -> tuple[SelectionChange[StackChoice], ...]:
    """The "Change" menu: the other choice, and forget a kept one."""

    other = (SelectionChange(SESSION_ONLY, StackChoice.SESSION) if choice == StackChoice.KEEP
             else SelectionChange(SESSION_AND_PROJECT, StackChoice.KEEP))
    return (other,) if choice is None else (other, SelectionChange[StackChoice](SELECT_AGAIN, None))


def series_lines(stack: ProjectStack, workspace: Workspace) -> list[str]:
    """What a stack's Context says of its session tilt series: the name when it can be opened, then the reason.

    Nothing with no session tilt series loaded: then there is nothing to link to.
    """
    if not workspace.acquisition_index.series:
        return []
    link = workspace.stack_links[stack.id]
    series = workspace.series_of_stack(stack)
    if series is not None:
        return [series.name, link.explanation]
    return [NOT_LINKED if link.explanation == NO_EVIDENCE else link.explanation]


def stack_lines(series: TiltSeries, workspace: Workspace) -> list[str]:
    """One line for each project that has a stack of ``series``, in ``Workspace.stacks_of_series`` order."""

    return [workspace.folder_label(stack.source_id) + ("" if workspace.stack_shown(stack) else " · not shown")
            for stack in workspace.stacks_of_series(series)]

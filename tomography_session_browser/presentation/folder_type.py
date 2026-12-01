"""Words for what a load asks, the shape of its pop-up, and for how a source's type was found.

The pop-up for MRC files that no record decides (rule 5; owner D12, D13 a) and
for a Warp project's two denoised folders (Warp format review D3), the "Read
as" and "Denoised" lines in Context with their "Change" menus (D15 a), and
the PDF's folder line for Warp file names. Text is short STE, as approved on
the mockup boards. Display only: the rules are in the parsers.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Generic, TypeVar

from tomography_session_browser.domain.display_names import count_phrase
from tomography_session_browser.domain.folder_type import (
    Answer, DenoisedFolder, DenoisedQuestion, FolderQuestion, Question, ReadAs, TypeFoundBy, UndecidedFile,
    WarpDenoised,
)
from tomography_session_browser.domain.project_stack import StackChoice
from tomography_session_browser.services.session_intake import READ_AS_WORDS

#: What one "Change" menu keeps: a ``ReadAs`` (D15 a), a ``WarpDenoised`` folder (D3) or a ``StackChoice``.
AnswerT = TypeVar("AnswerT", ReadAs, WarpDenoised, StackChoice)

QUESTION_BODY = (
    "The app cannot find the type of these MRC files. "
    "They have no MDOC file, no extended header and no Warp name."
)
QUESTION_NOTE = "The app keeps your selection for this folder. You can change it in Context. The files do not change."
QUESTION_COLUMNS = ("File", "X × Y", "Sections", "Pixel size")
DO_NOT_LOAD = "Do not load"
#: The receipt's reason for a folder the user did not load from the pop-up.
NOT_LOADED_BY_SELECTION = "You selected “Do not load”"
#: The Context line for a folder read by Warp's file names (rule 4), and the note under it.
READ_BY_WARP_NAMES = "Read as: tomograms, by Warp file names"
NO_PROJECT_NOTE = (
    "No Warp project folder holds these files. "
    "Thus, links to tilt series, CTF data and frame data are not available."
)
CHANGE_SELECTION = "Change"
SELECT_AGAIN = "Select again at next load"
DO_NOT_LOAD_FOLDER = "Do not load this folder"
#: The pop-up for a Warp project with two denoised folders (D3, as on the approved board).
DENOISED_TITLE = "Select the denoised folder"
DENOISED_BODY = ("This Warp project has two folders of denoised tomograms. "
                 "Select the folder that the app shows as Denoised.")
DENOISED_NOTE = "The app keeps your selection for this project. You can change it in Context. The files do not change."
DENOISED_COLUMNS = ("Folder", "Volumes", "Pixel size", "Date")


def question_title(question: FolderQuestion) -> str:
    return f"Select the type of {count_phrase(len(question.files), 'file')}"


def folder_chip(position: tuple[int, int]) -> str:
    """"Folder 1 of 3" when one load asks about two or more folders; empty for one (D13 a)."""

    number, total = position
    return f"Folder {number} of {total}" if total > 1 else ""


def file_cells(file: UndecidedFile) -> tuple[str, str, str, str]:
    """One table row: name, X × Y, sections and pixel size ("–" when the header has none)."""

    nx, ny, nz = file.size
    # Two decimals, as Context (Q-T11): 1.05 Å must not read as 1.0 Å.
    pixel = f"{file.pixel_size:.2f} Å" if file.pixel_size is not None else "–"
    return file.path.name, f"{nx} × {ny}", f"{nz:,}", pixel


def denoised_cells(folder: DenoisedFolder) -> tuple[str, str, str, str]:
    """One table row: the folder, its volume count, the pixel sizes in its Warp names, the newest volume's date."""

    # Two decimals (Q-T11): folders at 1.05 and 1.10 Å must not both read 1.1 Å.
    sizes = ", ".join(f"{size:.2f}" for size in folder.pixel_sizes)
    date = datetime.fromtimestamp(folder.newest).date().isoformat() if folder.newest is not None else "–"
    return folder.relative, f"{folder.volumes:,}", f"{sizes} Å" if sizes else "–", date


def use_folder(folder: WarpDenoised) -> str:
    """A button or menu item that selects one denoised folder: "Use warp_tiltseries/denoised"."""

    return f"Use {folder}"


@dataclass(frozen=True, slots=True)
class QuestionPrompt:
    """What the pop-up shows for one question; ``choices`` are the buttons right of ``skip``."""

    title: str
    path: Path
    body: str
    columns: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    #: The tooltip of each row's first cell (its full path).
    tips: tuple[str, ...]
    table_name: str
    note: str
    choices: tuple[tuple[str, Answer | StackChoice], ...]
    emblem: str
    skip: str = DO_NOT_LOAD
    skip_tip: str = ""


def question_prompt(question: Question) -> QuestionPrompt:
    """The pop-up for ``question``: the type of a folder's MRC files (rule 5), or a denoised folder (D3)."""

    if isinstance(question, DenoisedQuestion):
        return QuestionPrompt(
            DENOISED_TITLE, question.path, DENOISED_BODY, DENOISED_COLUMNS, tuple(denoised_cells(folder) for folder in question.folders),
            tuple(str(question.path / folder.relative) for folder in question.folders), "Denoised folders",
            DENOISED_NOTE, tuple((use_folder(folder.relative), folder.relative) for folder in question.folders), "folder")
    return QuestionPrompt(
        question_title(question), question.path, QUESTION_BODY, QUESTION_COLUMNS, tuple(file_cells(file) for file in question.files),
        tuple(str(file.path) for file in question.files), "MRC files without a type", QUESTION_NOTE,
        tuple((READ_AS_WORDS[selection].capitalize(), selection) for selection in (ReadAs.TILT_SERIES, ReadAs.TOMOGRAMS)),
        "file-question")


def selection_text(selection: ReadAs, *, capital: bool = False) -> str:
    """"tomograms · your selection" (or "Tilt series · your selection" for a key/value row)."""

    words = READ_AS_WORDS[selection]
    return f"{words[:1].upper() + words[1:] if capital else words} · your selection"


def read_as_line(found_by: TypeFoundBy | None) -> str:
    """The Context line for a processing folder (it holds tomograms); empty when a record gave the type."""

    if found_by == TypeFoundBy.WARP_NAMES:
        return READ_BY_WARP_NAMES
    if found_by == TypeFoundBy.SELECTION:
        return f"Read as: {selection_text(ReadAs.TOMOGRAMS)}"
    return ""


@dataclass(frozen=True, slots=True)
class SelectionChange(Generic[AnswerT]):
    """One item of a "Change" menu: its label and the answer it keeps (None asks again)."""

    label: str
    selection: AnswerT | None
    remove: bool = False


def selection_changes(current: ReadAs) -> tuple[SelectionChange[ReadAs], ...]:
    """The "Change" menu for a folder read by the user's selection (D15 a); each loads it again."""

    other = ReadAs.TILT_SERIES if current == ReadAs.TOMOGRAMS else ReadAs.TOMOGRAMS
    return (
        SelectionChange(f"Read as {READ_AS_WORDS[other]}", other),
        SelectionChange[ReadAs](SELECT_AGAIN, None),
        SelectionChange[ReadAs](DO_NOT_LOAD_FOLDER, None, remove=True),
    )


def denoised_changes(current: WarpDenoised) -> tuple[SelectionChange[WarpDenoised], ...]:
    """The "Change" menu for a Warp project's selected denoised folder (D3); each loads the project again."""

    others = tuple(SelectionChange(use_folder(folder), folder) for folder in WarpDenoised if folder != current)
    return (*others, SelectionChange[WarpDenoised](SELECT_AGAIN, None))


def warp_names_note_line(label: str) -> str:
    """The PDF's folder line for a folder read by Warp's file names (D15 a): the same note."""

    return f"{label} · {NO_PROJECT_NOTE}"

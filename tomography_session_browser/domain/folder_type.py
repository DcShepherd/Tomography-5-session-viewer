"""How the app finds the type of MRC files that have no MDOC (owner D7–D16, 20 November 2026).

The first rule that applies wins: a verified Warp project; an extended header
(a tilt series); a header that records a volume; Warp's tomogram name (a
tomogram); otherwise, for a file with more than one section, the user's
selection. A file with one section keeps the acquisition rule.

A verified Warp project whose two denoised folders both hold tomograms is
asked about in the same queue (``DenoisedQuestion``, Warp format review D3,
21 November 2026).
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path


class ReadAs(StrEnum):
    """The user's selection for a folder whose MRC files no record decides.

    Kept in the app's settings by folder, never in the folder. "Do not load"
    is not kept: the folder is asked about again at the next load.
    """

    TOMOGRAMS = "tomograms"
    TILT_SERIES = "tilt_series"


class TypeFoundBy(StrEnum):
    """How the app found a source's type when no record says it (Context shows it)."""

    #: Warp's tomogram file names, with no Warp project above the folder (rule 4).
    WARP_NAMES = "warp_names"
    #: The user's selection (rule 5).
    SELECTION = "selection"


@dataclass(frozen=True, slots=True)
class UndecidedFile:
    """An MRC file that no record decides, as its header gives it (rule 5)."""

    path: Path
    size: tuple[int, int, int]
    #: Ångström per pixel from the header's cell, or None when the header has none.
    pixel_size: float | None


@dataclass(frozen=True, slots=True)
class FolderQuestion:
    """A folder to ask about: the selection decides how all of its ``files`` load."""

    path: Path
    files: tuple[UndecidedFile, ...]


class WarpDenoised(StrEnum):
    """A folder of a Warp project's denoised tomograms, inside the project.

    When both hold a volume with Warp's tomogram name, the user selects one
    (Warp format review D3, 21 November 2026). The selection is kept in the
    app's settings by project, never in the project.
    """

    #: Noise2Map run from the project root.
    ROOT = "denoised"
    #: WarpTools ``ts_apply_denoiser`` (v2.0.0dev37 and later).
    TILT_SERIES = "warp_tiltseries/denoised"


@dataclass(frozen=True, slots=True)
class DenoisedFolder:
    """One folder of a Warp project's denoised tomograms, as its names and dates give it."""

    #: The folder inside the project.
    relative: WarpDenoised
    #: The volume files that the folder would load (Noise2Map half maps are not loaded).
    volumes: int
    #: The pixel sizes in the volumes' Warp names, in Ångström, smallest first.
    pixel_sizes: tuple[float, ...]
    #: The modification time of the newest of those volumes (POSIX seconds), or None.
    newest: float | None


@dataclass(frozen=True, slots=True)
class DenoisedQuestion:
    """A Warp project whose two denoised folders both hold tomograms (Warp format review D3).

    The user selects the folder that the app shows as Denoised. The app keeps
    the selection in its settings by project, never in the project.
    """

    path: Path
    folders: tuple[DenoisedFolder, ...]


#: What a load asks the user before it reads a folder: one pop-up each, in one queue.
Question = FolderQuestion | DenoisedQuestion
#: The user's answer to a ``Question``: how to read a folder's MRC files
#: (``FolderQuestion``), or the denoised folder a Warp project shows (``DenoisedQuestion``).
Answer = ReadAs | WarpDenoised

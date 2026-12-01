"""The tilt stacks that a Warp or IMOD project holds, from the project's own records.

A stack's header does not decide here: a ``.st`` can have space group 1, as a
volume has. Warp's fixed position and name identify a Warp stack, and the
``InputFile`` of ``newst.com`` and ``prenewst.com`` identifies an IMOD stack.

A frame has a movie and an angle only from a record that names them. An angle
is shown as recorded: Warp can record the opposite sign of the microscope's
(``ts_import --dont_invert``), and the app does not change it.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

from tomography_session_browser.domain.acquisition import AcquisitionEvidence, Evidence, movie_name
from tomography_session_browser.domain.display_names import count_phrase, names_text
from tomography_session_browser.domain.identity import path_identity_key
from tomography_session_browser.domain.project_stack import (
    MDOC_ANGLE, WARP_ANGLE, FrameTable, ProjectStack, StackFrame,
)
from tomography_session_browser.parsers.acquisition_evidence import (
    WARP_MDOC_FOLDERS, parse_mdoc_angles, parse_tomostar_tilts, parse_warp_views, read_metadata,
    reconstruction_evidence, warp_evidence, warp_mdoc_names,
)
from tomography_session_browser.parsers.imod_commands import literal_path, parameter, read_command, standard_input
from tomography_session_browser.parsers.imod_transforms import parse_angles
from tomography_session_browser.parsers.mrc_parser import read_mrc_metadata
from tomography_session_browser.parsers.path_utils import natural_key
from tomography_session_browser.parsers.volume_header import CLOUD_ONLY_FILE_WARNING, is_cloud_placeholder

WARP_STACKS = "warp_tiltseries/tiltstack"
#: The IMOD command files that name the stack. If both are there, they must name one file.
IMOD_STACK_COMMANDS = ("newst.com", "prenewst.com")
#: A dual-axis folder has one of these. It offers no stack.
DUAL_AXIS_COMMANDS = ("tilta.com", "tiltb.com")
NOT_MATCHED = "The app does not match frames to angles."

Found = tuple[tuple[ProjectStack, ...], tuple[str, ...]]


def warp_stacks(root: Path) -> Found:
    """Each ``tiltstack/<series>/<series>.st``, and a warning for each one that cannot be used.

    The name is exact, so an ``_ali`` or ``_preali`` file beside it never matches.
    """
    folder = root / WARP_STACKS
    try:
        if not folder.is_dir():
            return (), ()
        entries = sorted((entry for entry in folder.iterdir() if entry.is_dir()), key=lambda item: natural_key(item.name))
    except OSError as exc:
        return (), (f"{WARP_STACKS}: {exc}",)
    stacks: list[ProjectStack] = []
    issues: list[str] = []
    missing: list[str] = []
    for entry in entries:
        path = entry / f"{entry.name}.st"
        if not path.exists() and not path.is_symlink():
            missing.append(entry.name)
            continue
        _add(stacks, issues, path, root, lambda sections, series=entry.name: warp_frames(root, series, sections),
             lambda series=entry.name: warp_evidence(root, series))
    if missing:
        issues.append(f"{WARP_STACKS}: {count_phrase(len(missing), 'folder')} without a tilt stack: {names_text(missing)}.")
    return tuple(stacks), tuple(issues)


def imod_stacks(root: Path) -> Found:
    """The one stack that ``newst.com`` and ``prenewst.com`` name. A name alone is not enough."""
    if any((root / name).exists() for name in DUAL_AXIS_COMMANDS):
        return (), ()
    named: dict[str, Path] = {}
    issues: list[str] = []
    for name in IMOD_STACK_COMMANDS:
        command = root / name
        try:
            if command.is_file():
                raw = parameter(standard_input(read_command(command), "newstack"), "InputFile")
                literal_path(raw, root)  # Refuses a path that leads out of this folder.
                named[name] = root / raw.strip("\"'").replace("\\", "/")
        except (OSError, ValueError) as exc:
            issues.append(f"{name}: {exc}")
    if not named or issues:
        return (), tuple(issues)
    if len({path_identity_key(path) for path in named.values()}) > 1:
        return (), (f"{' and '.join(named)} name different tilt stacks. The app does not choose between them.",)
    stacks: list[ProjectStack] = []
    path = next(iter(named.values()))
    # Only the MDOC beside the stack. A stack is not evidence for itself (steps D and E are a tomogram's).
    _add(stacks, issues, path, root, lambda sections: imod_frames(path, sections),
         lambda: replace(reconstruction_evidence(path), stacks=()))
    return tuple(stacks), tuple(issues)


def _add(stacks: list[ProjectStack], issues: list[str], path: Path, root: Path,
         frames: Callable[[int], FrameTable], evidence: Callable[[], AcquisitionEvidence]) -> None:
    """Add the stack at ``path``, or the reason why it is not used. No file is downloaded."""
    relative = path.relative_to(root).as_posix()
    try:
        try:
            target = path.resolve(strict=True)
        except (OSError, RuntimeError):
            raise ValueError("the file was not found") from None
        if not target.is_relative_to(root.resolve()):
            raise ValueError("it is a link to a file outside this folder")
        if is_cloud_placeholder(target):
            issues.append(f"{relative}: {CLOUD_ONLY_FILE_WARNING}")
            return
        metadata = read_mrc_metadata(path)
        if not metadata.nz:
            raise ValueError("its MRC header cannot be read")
        if metadata.nz == 1:
            raise ValueError("it has one section, so it is not a tilt stack")
        source_key = path_identity_key(root)
        stacks.append(ProjectStack(f"{source_key}::{relative}", source_key, root.name, path.stem, path, metadata,
                                   frames(metadata.nz), evidence()))
    except (OSError, ValueError) as exc:
        issues.append(f"{relative} was not loaded as a tilt stack: {str(exc).rstrip('.')}.")


# ------------------------------------------------------------------------ frame tables


def warp_frames(root: Path, series: str, sections: int) -> FrameTable:
    """Warp writes the views that it uses, in their recorded order, and no movie names.

    So the XML is the table. With no XML, the tomostar is, when its rows are as
    many as the sections. Two records that disagree give no table.
    """
    xml, tomostar = f"{series}.xml", f"{series}.tomostar"
    views = read_metadata(root / "warp_tiltseries" / xml, parse_warp_views)
    tilts = read_metadata(root / "tomostar" / tomostar, parse_tomostar_tilts)
    rows = tilts.value or ()
    if views.state == "complete" and views.value is not None:
        table, path, total = xml, root / "warp_tiltseries" / xml, len(views.value)
        movies = [movie for movie, used in views.value if used]
        names = [movie_name(movie) for movie in movies]
        kept = frozenset(names)
        listed = [name for movie, _ in rows if (name := movie_name(movie)) in kept]
        if rows and listed != names and len(movies) == sections:
            return _no_table(f"{xml} and {tomostar} do not list the same movies in the same order.")
    elif views.state == "incomplete":
        return _no_table(f"{xml} cannot be read as a list of views.")
    elif rows:
        table, path, total = tomostar, root / "tomostar" / tomostar, len(rows)
        movies = [movie for movie, _ in rows]
    else:
        return _no_table(f"{tomostar} cannot be read as a list of views." if tilts.state == "incomplete"
                         else f"There is no {xml} or {tomostar}.")
    if len(movies) != sections:
        described = f"{total} views" if len(movies) == total else f"{len(movies)} of {total} views in use"
        return _no_table(f"The stack has {sections} frames and {table} has {described}.")
    if len({movie_name(movie) for movie in movies}) != len(movies):
        return _no_table(f"{table} names one movie twice.")
    mdoc, mdoc_files, not_chosen = _mdoc_angles(root, series)
    warp = _one_angle_each([(movie_name(movie), angle) for movie, angle in rows if angle is not None])
    frames = tuple(_frame(movie, mdoc, warp) for movie in movies)
    files = [("Frame table", path), *mdoc_files]
    if path.name != tomostar and any(frame.angle_source == WARP_ANGLE for frame in frames):
        files.append(("Angles", root / "tomostar" / tomostar))
    return FrameTable(frames, total, reason=not_chosen, files=tuple(files))


def _no_table(reason: str) -> FrameTable:
    return FrameTable(reason=f"{reason} {NOT_MATCHED}")


def _frame(movie: Path, mdoc: dict[str, float], warp: dict[str, float]) -> StackFrame:
    name = movie_name(movie)
    shown = str(movie).replace("\\", "/").rsplit("/", 1)[-1]
    for angles, source in ((mdoc, MDOC_ANGLE), (warp, WARP_ANGLE)):
        if name in angles:
            return StackFrame(shown, angles[name], source)
    return StackFrame(shown)


def _mdoc_angles(root: Path, series: str) -> tuple[dict[str, float], list[tuple[str, Path]], str]:
    """The angles that the project's MDOC copies give by movie; a movie that two copies disagree on is absent.

    When a folder has both MDOC names, the app does not choose between them, as
    for link evidence (Warp format review D5), and the third value says so:
    without it, a tomostar angle would stand in with no reason given.
    """
    pairs: list[tuple[str, float]] = []
    files: list[tuple[str, Path]] = []
    notes: list[str] = []
    for folder in WARP_MDOC_FOLDERS:
        present = [path for name in warp_mdoc_names(series) if (path := root / folder / name).is_file()]
        if len(present) > 1:
            notes.append(f"{folder} has both {' and '.join(path.name for path in present)}. "
                         "The app does not choose between them, so it uses no angle from them.")
        elif present and (block := read_metadata(present[0], parse_mdoc_angles)).value:
            pairs += block.value.items()
            files.append(("MDOC", present[0]))
    return _one_angle_each(pairs), files, " ".join(notes)


def _one_angle_each(pairs: Sequence[tuple[str, float]]) -> dict[str, float]:
    """Each movie's angle, without a movie that has two."""
    found: dict[str, set[float]] = {}
    for name, angle in pairs:
        found.setdefault(name, set()).add(angle)
    return {name: next(iter(angles)) for name, angles in found.items() if len(angles) == 1}


def imod_frames(stack: Path, sections: int) -> FrameTable:
    """``.rawtlt``, then ``.tlt``, when it has one angle for each section. IMOD records no movies."""
    for suffix in (".rawtlt", ".tlt"):
        path = stack.with_suffix(suffix)
        block: Evidence[tuple[float, ...]] = read_metadata(path, lambda text, _base: parse_angles(text, path.name))
        if block.value is not None and len(block.value) == sections:
            return FrameTable(tuple(StackFrame(angle=angle, angle_source=path.name) for angle in block.value),
                              files=(("Angles", path),))
    return _no_table(f"There is no {stack.stem}.rawtlt or {stack.stem}.tlt with {sections} angles.")

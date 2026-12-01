"""Application settings persistence.

Stores a small JSON document under the user's per-OS config directory so the
window restores theme, panel visibility, and last-tab choice between runs.
Deliberately tolerant: a corrupted or partially-written settings file is
treated as "no saved state" rather than an error. Saves replace the file
atomically, so a crash during a save no longer leaves a partial file.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Collection, Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from tomography_session_browser.domain.folder_type import Answer, ReadAs, WarpDenoised
from tomography_session_browser.domain.identity import path_identity_key
from tomography_session_browser.domain.project_stack import StackChoice
from tomography_session_browser.services.atomic_files import atomic_write

LOGGER = logging.getLogger(__name__)


def _recent_history(value: Any) -> list[str]:
    """The stored recent folders that are usable, exactly as stored.

    Checks shape only. Two spellings of one folder both stay: readers ask
    ``recent_session_paths`` for distinct folders, and a save must not lose an
    entry that a case-sensitive filesystem may hold as a separate folder.
    """

    if not isinstance(value, list):
        return []
    return [path for path in value if isinstance(path, str) and path.strip()]


@dataclass
class Settings:
    theme: str = "dark"
    project_panel_visible: bool = True
    context_panel_visible: bool = True
    last_tab: str = "Session"
    recent_sessions: list[str] = field(default_factory=list)
    last_report_directory: str | None = None
    tomogram_snapshot_folder: str | None = None
    tomogram_memory_percent: int = 40
    tomogram_navigator_visible: bool = True
    tomogram_tags_splitter: list[int] = field(default_factory=lambda: [400, 240])
    # Movie export choices, remembered after a successful export (folder, Save,
    # Compression, Size, Shape, Framing, Loop-ready, label chips). Never the
    # source, planes, rate or end behaviour; the movie presenter validates them.
    tomogram_movie: dict[str, str | bool] = field(default_factory=dict)
    # Base64 of ``QWidget.saveGeometry()``: window size, position and
    # maximised state. Display preference only; empty means "first run".
    window_geometry: str = ""
    # The report dialog's "exposure thumbnails" option, as last chosen.
    report_exposure_thumbnails: bool = False
    # The report dialog's "linked tomograms" and "central slices" options, as
    # last chosen explicitly. Off the first time.
    report_tomograms: bool = False
    report_tomogram_slices: bool = False
    # How the user selected to read a folder whose MRC files no record decides
    # (owner D8 a): ``ReadAs`` values by folder identity key. Never in the folder.
    read_as: dict[str, str] = field(default_factory=dict)
    # The denoised folder the user selected for a Warp project with two
    # (Warp format review D3): ``WarpDenoised`` values by project identity key.
    warp_denoised: dict[str, str] = field(default_factory=dict)
    # What the Tilt series tab shows for a project whose stacks match a session:
    # ``StackChoice`` values by project identity key. With none, it shows the session.
    project_stacks: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Settings":
        # Be permissive: ignore unknown keys, fall back on defaults for bad
        # values. This prevents an old settings file from blocking startup
        # after a schema change.
        defaults = cls()
        report_dir = data.get("last_report_directory")
        geometry = data.get("window_geometry")
        return cls(
            theme=str(data.get("theme", defaults.theme)) or defaults.theme,
            project_panel_visible=bool(data.get("project_panel_visible", defaults.project_panel_visible)),
            context_panel_visible=bool(data.get("context_panel_visible", defaults.context_panel_visible)),
            last_tab=str(data.get("last_tab", defaults.last_tab)) or defaults.last_tab,
            recent_sessions=_recent_history(data.get("recent_sessions")),
            last_report_directory=str(report_dir) if report_dir else None,
            window_geometry=geometry if isinstance(geometry, str) else defaults.window_geometry,
            report_exposure_thumbnails=data.get("report_exposure_thumbnails") is True,
            report_tomograms=data.get("report_tomograms") is True,
            report_tomogram_slices=data.get("report_tomogram_slices") is True,
            tomogram_snapshot_folder=data.get("tomogram_snapshot_folder") if isinstance(data.get("tomogram_snapshot_folder"), str) else None,
            tomogram_memory_percent=data["tomogram_memory_percent"] if type(data.get("tomogram_memory_percent")) is int and 10 <= data["tomogram_memory_percent"] <= 60 else 40,
            tomogram_navigator_visible=data["tomogram_navigator_visible"] if type(data.get("tomogram_navigator_visible")) is bool else True,
            tomogram_tags_splitter=list(data["tomogram_tags_splitter"]) if isinstance(data.get("tomogram_tags_splitter"), list)
                and len(data["tomogram_tags_splitter"]) == 2 and all(type(v) is int and 0 < v <= 10000 for v in data["tomogram_tags_splitter"])
                else [400, 240],
            tomogram_movie={key: value for key, value in data["tomogram_movie"].items()
                            if isinstance(key, str) and type(value) in (str, bool)}
                if isinstance(data.get("tomogram_movie"), dict) else {},
            read_as={key: value for key, value in data["read_as"].items()
                     if isinstance(key, str) and value in tuple(ReadAs)}
                if isinstance(data.get("read_as"), dict) else {},
            warp_denoised={key: value for key, value in data["warp_denoised"].items()
                           if isinstance(key, str) and value in tuple(WarpDenoised)}
                if isinstance(data.get("warp_denoised"), dict) else {},
            project_stacks={key: value for key, value in data["project_stacks"].items()
                            if isinstance(key, str) and value in tuple(StackChoice)}
                if isinstance(data.get("project_stacks"), dict) else {},
        )


def _config_dir() -> Path:
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "TomographySessionBrowser"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / "TomographySessionBrowser"
    return Path.home() / ".config" / "TomographySessionBrowser"


def settings_path() -> Path:
    return _config_dir() / "settings.json"


def load_settings(path: Path | None = None) -> Settings:
    target = path or settings_path()
    try:
        if not target.exists():
            return Settings()
        text = target.read_text(encoding="utf-8")
        data = json.loads(text)
        if not isinstance(data, dict):
            return Settings()
        return Settings.from_dict(data)
    except (OSError, ValueError) as exc:
        LOGGER.warning("Could not read settings from %s: %s", target, exc)
        return Settings()


def save_settings(settings: Settings, path: Path | None = None) -> None:
    """Replace the settings file in one step; never raise.

    The text goes to a sibling temporary first, so a crash or a refused
    replace leaves the earlier file whole. The settings folder is outside
    every source root, so no root is protected. Callers are on the GUI thread
    and expect no exception: a refused path (``ValueError``) or an unresolvable
    one (``RuntimeError``) is logged like a disk error.
    """

    target = path or settings_path()
    # Same bytes as the earlier ``write_text``, which wrote the platform's line endings.
    content = json.dumps(asdict(settings), indent=2).replace("\n", os.linesep).encode("utf-8")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(target, content, protected_roots=())
    except (OSError, ValueError, RuntimeError) as exc:
        LOGGER.warning("Could not save settings to %s: %s", target, exc)


def add_recent_session(settings: Settings, session_path: str, *, limit: int = 8) -> Settings:
    """Insert ``session_path`` at the head of recent sessions, deduped."""

    cleaned = [str(p) for p in settings.recent_sessions if p and p != session_path]
    cleaned.insert(0, session_path)
    settings.recent_sessions = cleaned[:limit]
    return settings


def read_as_selections(settings: Settings) -> dict[str, ReadAs]:
    """The kept selections by folder identity key (``SessionLoader`` reads them)."""

    return {key: ReadAs(value) for key, value in settings.read_as.items()}


def keep_read_as(settings: Settings, path: str | Path, selection: ReadAs | None) -> Settings:
    """Keep ``selection`` for the folder at ``path``; None forgets it, so the next load asks."""

    key = path_identity_key(path)
    if selection is None:
        settings.read_as.pop(key, None)
    else:
        settings.read_as[key] = selection.value
    return settings


def denoised_selections(settings: Settings) -> dict[str, WarpDenoised]:
    """The kept denoised folders by Warp project identity key (``SessionLoader`` reads them)."""

    return {key: WarpDenoised(value) for key, value in settings.warp_denoised.items()}


def keep_denoised(settings: Settings, path: str | Path, folder: WarpDenoised | None) -> Settings:
    """Keep ``folder`` as the denoised folder of the Warp project at ``path``; None forgets it, so the next load asks."""

    key = path_identity_key(path)
    if folder is None:
        settings.warp_denoised.pop(key, None)
    else:
        settings.warp_denoised[key] = folder.value
    return settings


def stack_choices(settings: Settings) -> dict[str, StackChoice]:
    """The kept choices by project identity key (``Workspace.stack_choices``)."""

    return {key: StackChoice(value) for key, value in settings.project_stacks.items()}


def keep_stack_choice(settings: Settings, path: str | Path, choice: StackChoice | None) -> Settings:
    """Keep ``choice`` for the project at ``path``; None forgets it, so a load asks again."""

    key = path_identity_key(path)
    if choice is None:
        settings.project_stacks.pop(key, None)
    else:
        settings.project_stacks[key] = choice.value
    return settings


def keep_answer(settings: Settings, path: str | Path, answer: Answer) -> Settings:
    """Keep the answer to a pop-up's question about the folder or Warp project at ``path`` (rule 5, D3)."""

    if isinstance(answer, WarpDenoised):
        return keep_denoised(settings, path, answer)
    return keep_read_as(settings, path, answer)


def recent_session_paths(
    recent: Iterable[str],
    *,
    excluded_keys: Collection[str] = (),
) -> tuple[str, ...]:
    """Distinct non-blank recent folders outside ``excluded_keys``, in input order.

    ``recent`` runs newest first, so each folder keeps its newest spelling. Paths
    come back as stored. This only compares text: it never looks at the disk, so
    a folder on an offline share cannot stall the caller.
    """

    seen = set(excluded_keys)
    distinct: list[str] = []
    for path in recent:
        if not path.strip():
            continue
        key = path_identity_key(path)
        if key not in seen:
            seen.add(key)
            distinct.append(path)
    return tuple(distinct)

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Never

from tomography_session_browser.domain.folder_type import (
    Answer, DenoisedQuestion, FolderQuestion, Question, ReadAs, TypeFoundBy, WarpDenoised,
)
from tomography_session_browser.domain.identity import path_identity_key
from tomography_session_browser.domain.tomograms import ProcessingSource
from tomography_session_browser.parsers.processing_intake import (
    load_processing_source, processing_pipelines, refusal_reason, source_root, undecided_files,
)
from tomography_session_browser.parsers.warp_intake import denoised_choice, is_warp_source, two_denoised_folders
from tomography_session_browser.domain.models import Session
from tomography_session_browser.domain.enums import SessionKind
from tomography_session_browser.diagnostics.profiling import NULL_PROFILE, LoadingProfiler
from tomography_session_browser.parsers.scan_progress import ScanProgress
from tomography_session_browser.parsers.session_scanner import SessionScanner
from tomography_session_browser.services.session_assembly import assemble_session
from tomography_session_browser.services.session_intake import FolderRefused, TypeNotSelected


def _none_kept() -> Mapping[str, Never]:
    """No kept answers: the default for a loader that is not given the settings."""
    return {}


class SessionLoader:
    """Classifies and loads one folder.

    ``selections`` gives the user's kept selections by folder identity key
    (``read_as_selections``), and ``denoised`` the kept denoised folder by Warp
    project identity key (``denoised_selections``). Both are asked each time,
    so a selection made while the app runs counts at the next check or load.
    """

    def __init__(self, scanner: SessionScanner | None = None, *,
                 selections: Callable[[], Mapping[str, ReadAs]] = _none_kept,
                 denoised: Callable[[], Mapping[str, WarpDenoised]] = _none_kept) -> None:
        self._scanner = scanner or SessionScanner()
        self._selections = selections
        self._denoised = denoised

    def load(
        self,
        path: str | Path,
        *,
        profile: LoadingProfiler = NULL_PROFILE,
        progress: ScanProgress | None = None,
    ) -> Session:
        """Parse and assemble the session before returning it to callers.

        ``progress`` hears the existing sample/part labels across both steps.
        It is display only; a failing callback never stops a load. A folder
        whose MRC files no record decides loads only by a kept selection
        (``question``): without one, ``TypeNotSelected``.
        """

        source = Path(path)
        with profile.phase("validate_session_folder"):
            if not source.exists():
                raise FileNotFoundError(f"Session folder does not exist: {source}")
            if not source.is_dir():
                raise NotADirectoryError(f"Session path is not a folder: {source}")
            # A Recent row skips the check, and the scanner classifies again by
            # itself, so a refused folder is refused here too (owner D2).
            if (reason := refusal_reason(source)) is not None and self.classify(source) == SessionKind.UNKNOWN:
                raise FolderRefused(reason)
            if isinstance(question := self.question(source), FolderQuestion):
                raise TypeNotSelected(question)
        session = self._scanner.load(source, profile=profile, progress=progress)
        if self.kept_selection(source) == ReadAs.TILT_SERIES:
            session.found_by = TypeFoundBy.SELECTION
        assemble_session(session, profile=profile, progress=progress)
        return session

    def load_processing(self, path: str | Path) -> ProcessingSource:
        """Read the processing folder at ``path`` with the user's kept answers (rule 5, D3).

        The kept denoised folder is passed as it is: ``load_warp_source`` reads
        it only while both denoised folders hold tomograms.
        """

        source = Path(path)
        return load_processing_source(source, selected=self.selection(source) == ReadAs.TOMOGRAMS,
                                      denoised=self._kept_denoised(source_root(source)))

    def selection(self, path: str | Path) -> ReadAs | None:
        """The user's kept selection for the folder at ``path``, if any (owner D8 a)."""

        return self._selections().get(path_identity_key(Path(path)))

    def kept_selection(self, path: str | Path) -> ReadAs | None:
        """The kept selection, when the folder still has MRC files that no record decides."""

        selection = self.selection(path)
        return selection if selection is not None and undecided_files(Path(path)) else None

    def _kept_denoised(self, root: Path) -> WarpDenoised | None:
        """The kept denoised folder of the Warp project at ``root``, whether it still counts or not (D3)."""

        return self._denoised().get(path_identity_key(root))

    def kept_answer(self, path: str | Path) -> Answer | None:
        """The kept answer that decides how ``path`` loads now, or None.

        A selection for MRC files that no record decides (rule 5), or the
        denoised folder of a Warp project whose two denoised folders both hold
        tomograms (D3). The project is the one that ``path`` loads.
        """

        if (selection := self.kept_selection(path)) is not None:
            return selection
        root = source_root(Path(path))
        folder = self._kept_denoised(root)
        return folder if folder is not None and is_warp_source(root) and two_denoised_folders(root) else None

    def question(self, path: str | Path) -> Question | None:
        """What the load asks before it reads ``path``, or None.

        A folder's MRC files that no record decides, with no selection kept
        (rule 5); or a Warp project's two denoised folders, with no kept
        selection of one (Warp format review D3). The project is the one that
        ``path`` loads, so a Warp output folder asks about its project.
        """

        source = Path(path)
        if self.selection(source) is None and self.classify(source) not in (SessionKind.PROCESSING, SessionKind.UNKNOWN):
            files = undecided_files(source)
            return FolderQuestion(source, files) if files else None
        root = source_root(source)
        if self._kept_denoised(root) is not None or not is_warp_source(root):
            return None
        folders = denoised_choice(root)
        return DenoisedQuestion(root, folders) if folders else None

    def classify(self, path: str | Path) -> SessionKind:
        source = Path(path)
        if not source.exists() or not source.is_dir():
            return SessionKind.UNKNOWN
        # Explicit acquisition metadata wins; the acquisition scanner's broad
        # MRC fallback must not consume a recognised processing output folder.
        if not any((source / name).is_file() for name in ("ScreeningSession.dm", "Session.dm")):
            if processing_pipelines(source, selected=self.selection(source) == ReadAs.TOMOGRAMS):
                return SessionKind.PROCESSING
            # Warp output with no Warp project above it: its volumes are not tilt series.
            if refusal_reason(source) is not None:
                return SessionKind.UNKNOWN
        return self._scanner.classify(source)

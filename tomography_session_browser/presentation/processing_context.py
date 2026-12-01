"""Source inventory and selection coverage from the shared Summary payload."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from tomography_session_browser.domain.folder_type import TypeFoundBy
from tomography_session_browser.domain.tomograms import ProcessingSource
from tomography_session_browser.domain.display_names import count_phrase
from tomography_session_browser.presentation.dashboard.tomogram_summary_input import TomogramSummaryInput
from tomography_session_browser.presentation.folder_type import NO_PROJECT_NOTE, read_as_line
from tomography_session_browser.services.session_intake import denoised_line
from tomography_session_browser.presentation.read_times import READ_INTO_APP, SourceReadTimes, read_time_text
from tomography_session_browser.presentation.stack_choice import StackMatch
from tomography_session_browser.presentation.tomogram_context import ContextFile
from tomography_session_browser.services.tomogram_links import COUNT_LABELS, link_step_counts


@dataclass(frozen=True, slots=True)
class SourceContext:
    source: ProcessingSource
    read_at: datetime | None
    versions: tuple[ContextFile, ...]
    #: The tilt stacks that match a loaded session; None when none does.
    stacks: StackMatch | None = None

    @property
    def empty_note(self) -> str:
        return '' if self.versions else 'No reconstruction versions are loaded. Refresh to read this source again.'


@dataclass(frozen=True, slots=True)
class ProcessingContext:
    key: str
    title: str
    count: int
    version: str | None
    missing: int
    sources: tuple[SourceContext, ...]
    links: tuple[tuple[str, int], ...]
    notice: str
    warnings: tuple[str, ...]

    def to_text(self) -> str:
        lines = [self.title, f'Tomograms: {self.count}', f'Version: {self.version or "All review versions"}']
        if self.missing:
            lines.append(f'{self.version} missing for {self.missing} of {count_phrase(self.count, "tomogram")}.')
        if self.notice:
            lines.append(self.notice)
        for value in self.sources:
            lines.append(f'Processing folder: {value.source.path}')
            if value.source.display_pipeline:
                lines.append(f'Pipeline: {value.source.display_pipeline}')
            if read_as := read_as_line(value.source.found_by):
                lines.append(read_as)
                if value.source.found_by == TypeFoundBy.WARP_NAMES:
                    lines.append(NO_PROJECT_NOTE)
            if (folder := value.source.denoised_folder) is not None:
                lines.append(denoised_line(folder))
            if value.stacks is not None:
                lines += [value.stacks.line, value.stacks.detail]
            lines += [f'{READ_INTO_APP}: {read_time_text(value.read_at)}', 'Source version folders:',
                      *(f'  {file.label}: {file.path}' for file in value.versions)]
            if value.empty_note:
                lines.append(value.empty_note)
        if self.links:
            lines += ['Parent links:', *(f'  {label}: {count}' for label, count in self.links)]
        if self.warnings:
            lines += ['Warnings:', *self.warnings]
        return '\n'.join(lines)


def folder_in_source(folder: Path, source: Path) -> str:
    """A version folder as its source holds it ("warp_tiltseries/denoised").

    Empty for the source folder itself or a folder outside it: the row then
    shows the folder's own name. Display only; the full path stays in the tooltip.
    """
    try:
        inside = folder.relative_to(source)
    except ValueError:
        return ""
    return "" if inside == Path(".") else inside.as_posix()


def processing_context(payload: TomogramSummaryInput, read_times: SourceReadTimes = SourceReadTimes(),
                       stacks: Mapping[str, StackMatch] | None = None) -> ProcessingContext:
    """``stacks``: the sources whose tilt stacks match a loaded session, by source id."""
    sources = []
    for source in payload.sources:
        # Inventory lists every observed source-version folder, not viewer fallbacks.
        folders = tuple(dict.fromkeys((volume.version, volume.path.parent) for item in source.tomograms for volume in item.volumes))
        sources.append(SourceContext(source, read_times.read_at(source), tuple(
            ContextFile(version, path, folder_in_source(path, source.path)) for version, path in folders),
            (stacks or {}).get(source.id)))
    links = tuple((COUNT_LABELS[step], count) for step, count in link_step_counts(row.link for row in payload.rows) if count)
    return ProcessingContext(payload.key, payload.title, len(payload.rows), payload.version,
        sum(row.volume is None for row in payload.rows) if payload.version else 0, tuple(sources), links, payload.notice,
        tuple(dict.fromkeys(warning for source in payload.sources for warning in source.warnings)))

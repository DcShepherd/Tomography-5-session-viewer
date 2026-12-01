"""One Qt-free Context model for displayed values, evidence and copied text."""
from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal

from tomography_session_browser.domain.identity import entity_key_text
from tomography_session_browser.domain.models import TiltSeries
from tomography_session_browser.domain.project_stack import ProjectStack
from tomography_session_browser.domain.recorded_metrics import RecordedMetric
from tomography_session_browser.domain.tomograms import ProcessingSource, Tomogram, Volume
from tomography_session_browser.presentation.stack_choice import NOT_LINKED
from tomography_session_browser.presentation.recorded_metrics import Ambiguous, display_factor, metric_number, single_metric
from tomography_session_browser.presentation.tomogram_calibration import open_warnings
from tomography_session_browser.presentation.volume_formatting import file_size, mode_text, per_axis_text, triple
from tomography_session_browser.services.alignment_links import AlignmentLink
from tomography_session_browser.services.denoising_links import DenoisingLink
from tomography_session_browser.services.tomogram_links import TomogramLink
from tomography_session_browser.services.volume.render import calibrated_spacing

ValueState = Literal['recorded', 'not_recorded', 'unresolved', 'absent', 'ambiguous']


@dataclass(frozen=True, slots=True)
class ValueEvidence:
    definition: str
    value: str
    unit: str
    source: str
    field: str
    qualifier: str

    def to_text(self) -> str:
        return '\n'.join((f'{self.value} {self.unit}'.rstrip(), f'Definition: {self.definition}',
                          f'Source: {self.source}', f'Field: {self.field}', self.qualifier))


@dataclass(frozen=True, slots=True)
class ContextValue:
    label: str
    value: str
    unit: str = ''
    qualifier: str = ''
    evidence: tuple[ValueEvidence, ...] = ()
    state: ValueState = 'recorded'
    #: A short mark beside the value, e.g. "By name" for a value lent on the name alone.
    tag: str = ''

    @property
    def display(self) -> str:
        return f'{self.value} {self.unit}'.rstrip()

    @property
    def detail(self) -> str:
        return '\n'.join(part for part in (self.label + ': ' + self.display, self.qualifier,
                                          *(evidence.to_text() for evidence in self.evidence)) if part)


@dataclass(frozen=True, slots=True)
class ValueTile:
    label: str
    values: tuple[ContextValue, ...]


def _name_in_sentence(label: str) -> str:
    """``Mean defocus`` → ``mean defocus``; an acronym such as ``CTF fit`` keeps its capitals."""

    return label if label[1:2].isupper() else label[:1].lower() + label[1:]


def recorded_tiles(tiles: tuple[ValueTile, ...]) -> tuple[ValueTile, ...]:
    """The tiles with something to show: a recorded, ambiguous, unresolved or absent value."""

    return tuple(tile for tile in tiles if not all(value.state == 'not_recorded' for value in tile.values))


def not_recorded_line(tiles: tuple[ValueTile, ...]) -> str:
    """One line naming the values not recorded (polish batch 8, B4), or '' when every one is."""

    names = [_name_in_sentence(tile.label) for tile in tiles
             if tile.values and all(value.state == 'not_recorded' for value in tile.values)]
    return 'Not recorded: ' + ', '.join(names) if names else ''


@dataclass(frozen=True, slots=True)
class ContextFile:
    label: str
    path: Path
    #: What the row shows for the path; empty shows the path's own name.
    name: str = ""


@dataclass(frozen=True, slots=True)
class ParentContext:
    label: str
    explanation: str
    target_key: str | None = None
    #: The target is a tilt stack of the tomogram's own project, not a session series.
    project_stack: bool = False


@dataclass(frozen=True, slots=True)
class AlignmentAction:
    """The link on the warning card ``card``: confirm the one same-name alignment job, or unlink it."""
    card: str
    label: str
    kind: Literal['confirm', 'unlink']


@dataclass(frozen=True, slots=True)
class TomogramContext:
    row_key: str
    name: str
    version: str
    parent: ParentContext
    tiles: tuple[ValueTile, ...]
    volume: tuple[ContextValue, ...]
    files: tuple[ContextFile, ...]
    alignment: str
    other_values: tuple[ContextValue, ...]
    header: tuple[ContextValue, ...]
    warnings: tuple[str, ...]
    alignment_action: AlignmentAction | None = None
    #: Where a cryoCARE denoised volume came from (batch 6), or ''.
    provenance: str = ''

    def to_text(self) -> str:
        lines = [f'Tomogram: {self.name}', f'Version: {self.version}', 'Parent:',
                 f'  {self.parent.label}', f'  {self.parent.explanation}', 'Recorded values:']
        for tile in self.tiles:
            lines += [f'  {tile.label} · {value.label}: {value.display}' for value in tile.values]
        lines += ['Volume:', *(f'  {value.label}: {value.display}' for value in self.volume),
                  'Files:', *(f'  {file.label}: {file.path}' for file in self.files),
                  'How each value was found:', *([self.provenance] if self.provenance else []), self.alignment]
        for value in (*[value for tile in self.tiles for value in tile.values], *self.other_values):
            lines.append(value.detail)
        lines += ['Header geometry:', *(value.detail for value in self.header)]
        if self.warnings:
            lines += ['Warnings:', *self.warnings]
        return '\n'.join(lines)


def source_path(source: ProcessingSource | None, recorded: str) -> Path:
    path = Path(recorded)
    return source.path / path if source is not None and not path.is_absolute() else path


def metric_value(metric: RecordedMetric, source: ProcessingSource | None, *, label: str | None = None,
                 factor: float = 1., unit: str | None = None) -> ContextValue:
    evidence = ValueEvidence(metric.definition, f'{metric.value:g}', metric.unit,
                             str(source_path(source, metric.source)), metric.field, metric.qualification)
    return ContextValue(label or metric.label, metric_number(metric, factor), unit or metric.unit,
                        metric.qualification, (evidence,))


def metric_tile(item: Tomogram, source: ProcessingSource | None, label: str,
                definitions: tuple[tuple[str, str], ...], by_name: tuple[RecordedMetric, ...] = ()) -> ValueTile:
    values = []
    for definition, name in definitions:
        found = single_metric(item, definition)
        if isinstance(found, RecordedMetric):
            factor, unit = display_factor(found)
            value = metric_value(found, source, label=name, factor=factor, unit=unit)
            values.append(replace(value, tag='By name') if found in by_name else value)
        elif isinstance(found, Ambiguous):
            metrics = tuple(metric for metric in item.processing.metrics if metric.definition == definition)
            values.append(ContextValue(name, 'Ambiguous recorded values',
                evidence=tuple(metric_value(metric, source).evidence[0] for metric in metrics), state='ambiguous'))
    return ValueTile(label, tuple(values) or (ContextValue(label, 'Not recorded', state='not_recorded'),))


def tomogram_context(item: Tomogram, volume: Volume | None, link: TomogramLink | None,
                     override: float | None = None, *, source: ProcessingSource | None = None,
                     parents: tuple[TiltSeries, ...] = (), alignment: AlignmentLink | None = None,
                     denoising: DenoisingLink | None = None, stack: ProjectStack | None = None) -> TomogramContext:
    # A stale widget must not lend another row's volume or calibration.
    if source is not None and source.id != item.source_id:
        source = None
    if volume is not None and not any(candidate == volume for candidate in item.volumes):
        volume, override = None, None
    matches = tuple(parent for parent in parents if link is not None and link.status == 'resolved'
                    and entity_key_text(parent) == link.target_key)
    parent = ParentContext(matches[0].name, link.explanation, link.target_key) if len(matches) == 1 and link else ParentContext(
        'Ambiguous' if link and link.status == 'ambiguous' else 'Unresolved',
        link.explanation + (' The recorded parent is not uniquely available in the loaded project.'
                            if link.status == 'resolved' else '') if link else 'No parent link has been recorded.')
    if stack is not None and (link is None or link.status != 'resolved'):
        # Ambiguous evidence stays stated. Without any, the stack is the answer.
        explanation = link.explanation if link is not None and link.status == 'ambiguous' else NOT_LINKED
        parent = ParentContext(f'{stack.name} · Project stack', explanation, entity_key_text(stack), project_stack=True)
    specs = (
        ('Thickness', (('warp.ctf_specimen_thickness', 'Warp CTF estimate'), ('imod.tomopitch.specimen_thickness', 'IMOD positioning'))),
        ('Residual', (('imod.tiltalign.mean', 'Mean residual'),)),
        ('CTF fit', (('warp.ctf_resolution', 'CTF fit'),)),
        ('Mean defocus', (('warp.ctf.defocus', 'Mean defocus'),)),
        ('Astigmatism', (('warp.ctf.defocus_delta', 'Astigmatism delta'),)),
    )
    lent = alignment.offer if alignment is not None and alignment.status == 'confirmed' else None
    by_name = lent.by_name.metrics if lent is not None else ()
    tiles = [metric_tile(item, source, label, definitions, by_name) for label, definitions in specs]
    fields: list[ContextValue] = []
    header: list[ContextValue] = []
    files: list[ContextFile] = []
    if volume is None:
        voxel = ContextValue('Voxel', 'Unavailable', qualifier='No reconstruction selected.', state='absent')
        fields.append(ContextValue('Volume', 'Absent', state='absent'))
    else:
        files += [ContextFile('Folder', volume.path.parent), ContextFile('Volume', volume.path)]
        grid = volume.grid
        spacing = calibrated_spacing(volume, override)
        if spacing is None:
            voxel = ContextValue('Voxel', 'Unresolved', qualifier='Voxel navigation only; no resolved physical calibration.', state='unresolved')
        else:
            # The tile collapses equal texts; the evidence keeps each recorded axis.
            value = per_axis_text(spacing)
            recorded = f'{spacing[0]:g}' if len(set(spacing)) == 1 else ' × '.join(f'{axis:g}' for axis in spacing)
            evidence = ValueEvidence('volume.effective_spacing', recorded, 'Å', str(volume.path),
                'User-confirmed spacing' if override is not None else 'MRC header spacing X, Y, Z',
                'Display-only override for this version; source unchanged.' if override is not None else 'Resolved header calibration.')
            voxel = ContextValue('Voxel', value, 'Å', evidence.qualifier, (evidence,))
        fields += [ContextValue('Size', ' × '.join(map(str, grid.shape_xyz)), qualifier='Physical X × Y × Z voxel dimensions.') if grid else
                   ContextValue('Size', 'Unresolved', qualifier='Volume header geometry is unavailable.', state='unresolved'),
                   ContextValue('Mode', mode_text(volume.dtype)), ContextValue('On disk', file_size(volume.fingerprint.size))]
        if grid is not None:
            for label, value, unit, field in (
                ('Axes', triple(grid.axes_crs), '', 'Column, row, section mapping'),
                ('Origin', triple(grid.origin_xyz), 'Å', 'MRC origin X, Y, Z'),
                ('Crop starts', triple(grid.starts_crs), '', 'MRC starts column, row, section'),
                ('Header spacing', ', '.join('Not recorded' if value is None else f'{value:g}' for value in grid.spacing_xyz), 'Å', 'MRC voxel size X, Y, Z')):
                header.append(ContextValue(label, value, unit, evidence=(ValueEvidence('volume.header', value, unit,
                                            str(volume.path), field, 'Recorded header geometry; no inferred registration.'),)))
        else:
            header.append(ContextValue('Header geometry', 'Unresolved', state='unresolved'))
    tiles.append(ValueTile('Voxel', (voxel,)))
    primary = {definition for _, definitions in specs for definition, _ in definitions}
    other = tuple(metric_value(metric, source) for metric in item.processing.metrics if metric.definition not in primary)
    for metric in item.processing.metrics:
        file = ContextFile('Thickness' if 'thickness' in metric.definition else 'Recorded metrics', source_path(source, metric.source))
        if not any(existing.path == file.path for existing in files):
            files.append(file)
    for line in item.processing.alignment.splitlines():
        if line.startswith('Alignment log: '):
            file = ContextFile('Alignment', source_path(source, line.removeprefix('Alignment log: ')))
            if not any(existing.path == file.path for existing in files):
                files.append(file)
    if (given := item.denoised_from) is not None:
        files += [ContextFile('Denoising config', given.config), ContextFile('Even input', given.even),
                  ContextFile('Odd input', given.odd)]
    warnings = tuple(dict.fromkeys((*item.warnings, *item.processing.warnings, *(link.warnings if link else ()),
                                   *(open_warnings(volume, override) if volume else ()))))
    return TomogramContext(item.id, item.name, volume.version if volume else 'Absent', parent, tuple(tiles),
                           tuple(fields), tuple(files), item.processing.alignment, other, tuple(header), warnings,
                           alignment_action(alignment), denoising.explanation if denoising is not None else '')


def alignment_action(link: AlignmentLink | None) -> AlignmentAction | None:
    if link is None or not link.signature:
        return None
    if link.status == 'confirmed':
        return AlignmentAction(link.explanation, 'Unlink', 'unlink')
    return AlignmentAction(link.explanation, 'Confirm by name', 'confirm')

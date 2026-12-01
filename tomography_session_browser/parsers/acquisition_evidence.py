"""Bounded metadata reads for linking; never searches neighbouring projects."""
from collections.abc import Callable
from datetime import datetime
from decimal import Decimal, InvalidOperation
import math
from pathlib import Path, PureWindowsPath
import re
import shlex
from typing import TypeVar
from xml.etree import ElementTree

from tomography_session_browser.domain.acquisition import (
    AcquisitionEvidence, Evidence, EvidenceFile, MdocSignature, TiltRecord, movie_name,
)
from tomography_session_browser.parsers.volume_header import is_cloud_placeholder
from tomography_session_browser.domain.reconstruction_names import reconstruction_stem

METADATA_LIMIT = 8 * 1024 * 1024
T = TypeVar('T')


def evidence_file(path: Path) -> EvidenceFile:
    target = path.resolve(strict=True)
    stat = target.stat()
    return EvidenceFile(target, stat.st_size, stat.st_mtime_ns)


def read_metadata(path: Path, parse: Callable[[str, Path], T]) -> Evidence[T]:
    """Resolve explicit symlinks only; changed/placeholder/partial data is failed evidence."""
    stamp = None
    try:
        # A dangling explicit symlink is incomplete, not an absent fallback.
        if not path.exists() and not path.is_symlink():
            return Evidence()
        stamp = evidence_file(path)
        if is_cloud_placeholder(stamp.path):
            raise ValueError('Cloud-only metadata; make it available locally and reload.')
        if stamp.size > METADATA_LIMIT:
            raise ValueError('Acquisition metadata exceeds the 8 MiB limit.')
        with stamp.path.open('rb') as stream:
            data = stream.read(METADATA_LIMIT+1)
        if len(data) > METADATA_LIMIT:
            raise ValueError('Acquisition metadata exceeds the 8 MiB limit.')
        value = parse(data.decode('utf-8-sig'), stamp.path.parent)
        if evidence_file(path) != stamp or is_cloud_placeholder(stamp.path):
            raise ValueError('Acquisition metadata changed while reading. Reload the folder.')
        return Evidence('complete', value, stamp)
    except (OSError, ValueError, RuntimeError, UnicodeError, ElementTree.ParseError) as exc:
        return Evidence('incomplete', source=stamp, issue=f'{path}: {exc}')


def recorded_path(raw: str, base: Path) -> Path:
    raw = raw.strip().strip('"\'')
    if not raw or '\x00' in raw:
        raise ValueError('Empty or invalid acquisition file path.')
    if raw.startswith('/') or PureWindowsPath(raw).is_absolute():
        return Path(raw)
    return (base / raw.replace('\\', '/')).resolve()


def parse_tomostar(text: str, base: Path) -> tuple[Path, ...]:
    return tuple(movie for movie, _angle in parse_tomostar_tilts(text, base))


def parse_tomostar_tilts(text: str, base: Path) -> tuple[tuple[Path, float | None], ...]:
    """Each row's movie and its recorded ``_wrpAngleTilt``, None when the row has no finite angle."""
    columns: list[str] = []
    rows: list[tuple[Path, float | None]] = []
    in_loop = False
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith('#') or line.startswith('data_'):
            continue
        if line == 'loop_':
            if in_loop:
                raise ValueError('Multiple tomostar loops are not supported as one acquisition table.')
            in_loop = True
            continue
        if line.startswith('_'):
            tokens = line.split()
            name = tokens[0]
            if name in columns or rows:
                raise ValueError('Duplicate or late tomostar column.')
            if len(tokens) > 1 and (len(tokens) != 2 or tokens[1] != f'#{len(columns)+1}'):
                raise ValueError('Tomostar column numbering is inconsistent.')
            columns.append(name)
            continue
        if not in_loop or '_wrpMovieName' not in columns:
            raise ValueError('Tomostar has no declared movie column.')
        fields = shlex.split(line, posix=False)
        if len(fields) != len(columns):
            raise ValueError('Tomostar row does not match its declared column count.')
        angle = fields[columns.index('_wrpAngleTilt')] if '_wrpAngleTilt' in columns else ''
        rows.append((recorded_path(fields[columns.index('_wrpMovieName')], base), finite_number(angle)))
    if not in_loop or '_wrpMovieName' not in columns:
        raise ValueError('Tomostar has no declared movie column.')
    if not rows:
        raise ValueError('Tomostar declares movies but has no complete data rows.')
    return tuple(rows)


def finite_number(text: str) -> float | None:
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def parse_warp_xml(text: str, base: Path) -> tuple[Path, ...]:
    tree = ElementTree.fromstring(text)
    values = [element.text or '' for element in tree.iter() if element.tag.rsplit('}', 1)[-1] == 'MoviePath']
    if any(not block.strip() for block in values):
        raise ValueError('Warp XML contains an empty MoviePath entry.')
    return tuple(recorded_path(value, base) for block in values for value in block.splitlines() if value.strip())


def parse_warp_views(text: str, base: Path) -> tuple[tuple[Path, bool], ...]:
    """Each view's movie, and whether Warp uses the view.

    ``Angles`` gives no value here, because Warp refines it. The number of its
    lines proves that the three lists describe the same views.
    """
    tree = ElementTree.fromstring(text)
    lists: dict[str, list[str]] = {}
    for name in ('MoviePath', 'UseTilt', 'Angles'):
        found = [element.text or '' for element in tree if element.tag.rsplit('}', 1)[-1] == name]
        if len(found) != 1:
            raise ValueError(f'Warp XML does not have one {name} list.')
        lists[name] = [line.strip() for line in found[0].strip().splitlines()]
    if len({len(lines) for lines in lists.values()}) != 1:
        raise ValueError('Warp XML lists different numbers of views.')
    used = [line.casefold() for line in lists['UseTilt']]
    if not all(value in ('true', 'false') for value in used):
        raise ValueError('Warp XML has an unknown UseTilt value.')
    return tuple((recorded_path(movie, base), value == 'true')
                 for movie, value in zip(lists['MoviePath'], used, strict=True))


def timestamp(value: str) -> str:
    """Canonical naive time, with recorded year width retained; no timezone/century guess."""
    value = ' '.join(value.split())
    # Tomography 5 writes 7 fractional digits; keep microseconds and drop the rest (never round).
    value = re.sub(r'(:\d{2}\.\d{6})\d+$', r'\1', value)
    # Only formats evidenced by MDOC fixtures: English month names and ISO dates.
    match = re.fullmatch(r'(\d{1,2})-([A-Za-z]{3})-(\d{2}|\d{4}) (\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?)', value)
    if match:
        day, month, year, clock = match.groups()
        months = {name: index for index, name in enumerate(
            ('jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'), 1)}
        if month.casefold() not in months:
            raise ValueError('Unknown MDOC month.')
        # Validate, but retain a two-digit year instead of inventing its century.
        numeric_year = int(year) if len(year) == 4 else 2000+int(year)
        date = f'{numeric_year:04d}-{months[month.casefold()]:02d}-{int(day):02d}T{clock}'
        parsed = datetime.fromisoformat(date)
        return f'{year}-{parsed.month:02d}-{parsed.day:02d}T{parsed:%H:%M:%S}.{parsed.microsecond:06d}'
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?', value):
        raise ValueError('Unrecognised MDOC DateTime; no timezone or date is inferred.')
    return datetime.fromisoformat(value).isoformat(timespec='microseconds')


def signature(header: dict, rows: list[tuple[int, dict]], expected_count: int | None = None) -> MdocSignature:
    if not rows or (expected_count is not None and expected_count != len(rows)):
        raise ValueError('MDOC tilt count is missing or disagrees with the stack.')
    if sorted(z for z, _ in rows) != list(range(len(rows))):
        raise ValueError('MDOC records have duplicate or missing ZValue indexes.')
    records = []
    for z, row in sorted(rows):
        try:
            angle = Decimal(str(row['TiltAngle']))
            time = timestamp(str(row['DateTime']))
        except (KeyError, InvalidOperation) as exc:
            raise ValueError('Every MDOC tilt requires a finite angle and DateTime.') from exc
        if not angle.is_finite():
            raise ValueError('Non-finite MDOC tilt angle.')
        records.append(TiltRecord(z, time, angle))
    if len({(row.timestamp, row.angle) for row in records}) != len(records):
        raise ValueError('Duplicate MDOC time/angle records.')
    image = header.get('ImageFile')
    return MdocSignature(tuple(records), str(image) if image else None)


def mdoc_rows(text: str) -> tuple[dict[str, str], list[tuple[int, dict[str, str]]], tuple[str, ...]]:
    """The header, each ``ZValue`` section, and the linking keys found twice in one section, in order."""
    header: dict[str, str] = {}
    rows: list[tuple[int, dict[str, str]]] = []
    current = header
    repeated: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        z = re.fullmatch(r'\[ZValue\s*=\s*(\d+)\]', line)
        if z:
            current = {}
            rows.append((int(z[1]), current))
        elif line.startswith('[') and line.endswith(']'):
            continue
        elif '=' in line:
            key, value = (part.strip() for part in line.split('=', 1))
            if key in current and key in ('SubFramePath', 'DateTime', 'TiltAngle', 'ImageFile'):
                repeated.append(key)
            current[key] = value
        else:
            raise ValueError('Malformed MDOC record.')
    if not rows:
        raise ValueError('MDOC has no tilt records.')
    return header, rows, tuple(repeated)


def parse_mdoc_angles(text: str, base: Path) -> dict[str, float]:
    """The recorded angle of each movie, by ``movie_name``. A movie that two sections name is absent."""
    _header, rows, repeated = mdoc_rows(text)
    if 'SubFramePath' in repeated or 'TiltAngle' in repeated:
        raise ValueError('An MDOC section has two movies or two angles.')
    angles: dict[str, float | None] = {}
    for _, row in rows:
        if path := row.get('SubFramePath'):
            name = movie_name(path)
            angles[name] = None if name in angles else finite_number(row.get('TiltAngle', ''))
    return {name: angle for name, angle in angles.items() if angle is not None}


def parse_mdoc_link(text: str, base: Path) -> tuple[tuple[Path, ...] | str, MdocSignature | str]:
    header, rows, repeated = mdoc_rows(text)
    movie_issue = 'Duplicate MDOC SubFramePath.' if 'SubFramePath' in repeated else ''
    record_issue = next((f'Duplicate MDOC {key}.' for key in reversed(repeated) if key != 'SubFramePath'), '')
    movies = tuple(recorded_path(row['SubFramePath'], base) for _, row in rows if row.get('SubFramePath'))
    if sorted(z for z, _ in rows) != list(range(len(rows))):
        movie_issue = 'Duplicate or missing MDOC ZValue indexes.'
    if any('SubFramePath' in row for _, row in rows) and (
            len(movies) != len(rows) or len({movie_name(p) for p in movies}) != len(movies)):
        movie_issue = 'MDOC movie list is partial or contains duplicate names.'
    try:
        record = signature(header, rows)
    except ValueError as exc:
        record = str(exc)  # Invalid C does not destroy independently complete movie evidence.
    return movie_issue or movies, record_issue or record


def read_mdoc_evidence(path: Path) -> AcquisitionEvidence:
    block = read_metadata(path, parse_mdoc_link)
    if block.state != 'complete' or block.value is None:
        return AcquisitionEvidence(movies=(Evidence(block.state, source=block.source, issue=block.issue),),
                                   mdocs=(Evidence(block.state, source=block.source, issue=block.issue),))
    movies, records = block.value
    return AcquisitionEvidence(movies=(Evidence('incomplete', source=block.source, issue=movies)
        if isinstance(movies, str) else Evidence('complete', movies, block.source),),
        mdocs=(Evidence('complete', records, block.source) if isinstance(records, MdocSignature)
               else Evidence('incomplete', source=block.source, issue=records),))


def stack_reference(path: Path) -> Evidence[Path]:
    try:
        if not path.exists() and not path.is_symlink():
            return Evidence()
        stamp = evidence_file(path)
        if is_cloud_placeholder(stamp.path):
            raise ValueError('Cloud-only stack; verification is deferred.')
        return Evidence('complete', stamp.path, stamp)
    except (OSError, ValueError, RuntimeError) as exc:
        return Evidence('incomplete', issue=f'{path}: {exc}')


#: Where a Warp project keeps its MDOC copies.
WARP_MDOC_FOLDERS = ('mdocs', 'mdoc')


def warp_mdoc_names(stem: str) -> tuple[str, str]:
    return f'{stem}.mdoc', f'{stem}.mrc.mdoc'


def warp_evidence(root: Path, stem: str) -> AcquisitionEvidence:
    movies = read_metadata(root/'tomostar'/f'{stem}.tomostar', parse_tomostar)
    if movies.state == 'absent':
        movies = read_metadata(root/'warp_tiltseries'/f'{stem}.xml', parse_warp_xml)
    # Current layout is plural. Retain the explicit local legacy "mdoc" copy too;
    # conflicting complete copies are kept as separate evidence, never first-wins.
    mdocs = tuple(block for folder in WARP_MDOC_FOLDERS for block in _warp_mdoc_blocks(root, folder, stem))
    return AcquisitionEvidence((movies,), mdocs)


def _warp_mdoc_blocks(root: Path, folder: str, stem: str) -> tuple[Evidence[MdocSignature], ...]:
    """The MDOC copy of ``stem`` in one folder: ``<stem>.mdoc`` or ``<stem>.mrc.mdoc``.

    WarpTools ``ts_import`` names a tilt series after ``<stem>.mrc.mdoc``. When
    both names are in one folder, the app does not choose between them: the
    block is incomplete, so link step C stops with that reason (Warp format
    review D5, 21 November 2026).
    """
    names = warp_mdoc_names(stem)
    found = {name: tuple(block for block in read_mdoc_evidence(root/folder/name).mdocs if block.state != 'absent')
             for name in names}
    present = [name for name in names if found[name]]
    if len(present) > 1:
        return (Evidence('incomplete', issue=f'{folder}/{names[0]} and {folder}/{names[1]} both exist. '
                                             'The app does not choose between them.'),)
    return tuple(block for name in present for block in found[name])


def reconstruction_evidence(output: Path) -> AcquisitionEvidence:
    """Only exact dataset metadata in the same folder; never parent/sibling searches."""
    stem = reconstruction_stem(output.stem)
    names = tuple(dict.fromkeys((output.stem, stem)))
    blocks = [read_mdoc_evidence(output.parent / (name + suffix))
              for name in names for suffix in ('.mdoc', '.st.mdoc', '.mrc.mdoc')]
    return AcquisitionEvidence(tuple(block for value in blocks for block in value.movies if block.state != 'absent'),
        tuple(block for value in blocks for block in value.mdocs if block.state != 'absent'),
        (stack_reference(output.parent / f'{stem}.st'),))

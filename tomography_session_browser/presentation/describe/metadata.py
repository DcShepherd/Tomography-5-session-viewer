"""Shape metadata, validation and acquisition settings for context descriptions."""
from __future__ import annotations

from collections.abc import Iterable
from statistics import median
from typing import Any
from tomography_session_browser.domain.coerce import float_or_none
from tomography_session_browser.domain.models import (
    MrcMetadata,
    TiltSeries,
)
from tomography_session_browser.domain.status import ValidationStatus
from tomography_session_browser.domain.units import (
    ANGSTROM,
    ANGSTROM_PER_PIXEL,
    DEGREE,
    MICROMETRE,
)
from tomography_session_browser.parsers.xml_parser import find_first
from tomography_session_browser.presentation.formatting import (
    MISSING_WORDS,
    NOT_RECORDED,
    UNKNOWN,
    angle_range_text,
    format_tilt_angle,
    binning_text,
    common_text,
    display_value,
    format_length_from_meters,
)
from tomography_session_browser.services.acquisition_metadata import (
    ACQUISITION_SPOT_LABEL,
    LEGACY_SPOT_LABEL,
    SEARCH_SPOT_LABEL,
    acquisition_setting_source,
    acquisition_setting_value,
    format_target_defocus_values,
    summarise_acquisition_setting,
)
from tomography_session_browser.services.item_status import display_status_label
from tomography_session_browser.services.tilt_series_validation import (
    HARD_FAILURE_THRESHOLD,
    SOURCE_INFERRED_MAJORITY,
    SOURCE_MRC_EXTENDED,
    SOURCE_SESSION_METADATA,
    UNREADABLE_STACK_REASON,
    TiltSeriesValidation,
    tilt_range_evidence,
)


def microscope_state_lines(metadata: dict[str, Any]) -> list[str]:
    """Surface instrument-identification fields recorded in SearchMap.xml.

    Vacuum mode, projection-chamber pressure, and sample pressure used to
    appear here, but they're not actionable signal for a review session
    (always ``Ready`` / 0 in practice), so the context panel omits them.
    Implicit pauses are inferred separately by the timeline service and
    clearly labelled there.
    """

    lines: list[str] = []
    instrument = find_first(metadata, "InstrumentModel")
    if isinstance(instrument, str) and instrument:
        lines.append(f"Instrument: {instrument}")

    voltage = find_first(metadata, "AccelerationVoltage")
    if voltage is not None:
        try:
            voltage_value = float(voltage)
            lines.append(f"Acceleration voltage: {voltage_value / 1000:.0f} kV")
        except (TypeError, ValueError):
            pass

    return lines


_EXPECTED_SOURCE_PHRASES = {
    SOURCE_SESSION_METADATA: "session metadata",
    SOURCE_MRC_EXTENDED: "the MRC extended header",
    SOURCE_INFERRED_MAJORITY: "the inferred session majority",
}


def tilt_series_validation_lines(
    tilt_series: TiltSeries,
    *,
    validation: TiltSeriesValidation,
    with_status: bool = True,
) -> list[str]:
    """Validation summary used by the right-hand context panel.

    Surfaces what the dashboard tile tooltips show about *why* a tilt series
    was flagged Failed or Incomplete without leaving the Tilt-series tab:
    the expected count and where it came from, the range, and the rule that
    failed it. The image count is the Summary's; the verdict is the status
    pill's, so ``with_status`` is false when the page beside the panel
    already carries that pill.
    """

    lines: list[str] = []
    if with_status:
        # The reviewer's word, as the list rows and the batch rows say it
        # ("Complete", not "COMPLETE"): the context panel draws it as the
        # same pill (harmonisation C1).
        lines.append(f"Status: {display_status_label(validation.status)}")
    # The image count and the count it is judged against, on one row (D9
    # V2.3): the Summary no longer repeats the count and Quality no longer
    # restates it as "Coverage". The source is the row's sub-line.
    source = _EXPECTED_SOURCE_PHRASES.get(validation.plan.source)
    expected = validation.plan.expected_count
    actual = validation.observation.reported_count
    count = str(actual) if actual is not None else "unknown"
    if expected is None:
        lines.append(f"Frames: {count} (expected count unknown)")
    elif source:
        lines.append(f"Frames: {count} of {expected} expected (expected count from {source})")
    else:
        lines.append(f"Frames: {count} of {expected} expected")
    planned, (low, high, step) = tilt_range_evidence(validation)
    if low is not None and high is not None:
        range_label = "Planned range" if planned else "Observed range"
        if step is not None:
            lines.append(
                f"{range_label}: {format_tilt_angle(low)} to {format_tilt_angle(high)} "
                f"at {format_tilt_angle(step)}"
            )
        else:
            lines.append(f"{range_label}: {format_tilt_angle(low)} to {format_tilt_angle(high)}")
    lines.extend(_validation_rule_lines(validation))
    return lines


def _validation_rule_lines(validation: TiltSeriesValidation) -> list[str]:
    """The rule behind a verdict, when the counts alone do not state it.

    "7 of 9 expected images present" only repeats the Summary and the
    expected row, so a complete or incomplete series says nothing more. A
    series under the hard floor names that rule; a missing stack or an
    unreadable one keeps the validator's own explanation.
    """

    actual = validation.observation.reported_count
    if not actual or UNREADABLE_STACK_REASON in validation.reason:
        return [f"Reason: {validation.reason}"] if validation.reason else []
    if validation.status == ValidationStatus.FAILED and actual < HARD_FAILURE_THRESHOLD:
        return [f"Rule: fewer than {HARD_FAILURE_THRESHOLD} frames"]
    if (validation.interrupted or validation.diagnostics
            or (validation.coverage is not None and validation.status != ValidationStatus.COMPLETE)):
        return [f"Reason: {validation.reason}"] if validation.reason else []
    return []


def tilt_series_quality_lines(
    tilt: TiltSeries,
    *,
    validation: TiltSeriesValidation,
) -> list[str]:
    """Return human-readable quality / completeness lines for a tilt series.

    Per the disk audit, mdoc files do not record explicit ``FocusError`` or
    ``Failed`` flags. The most useful indicators we *can* compute are:
    section-count vs. expected, defocus distribution stats, and a "no stack"
    flag when the .mrc disappears. Anything missing simply doesn't render.
    """

    lines: list[str] = []

    # Stack presence
    if tilt.mrc_path is None or not tilt.mrc_path.exists():
        lines.append("No stack on disk (mrc missing).")
        return lines  # everything else needs the stack

    # The frame count against the expected count is the Validation section's
    # "Frames" row and its verdict; it is not restated here (D9 V2.3).
    actual = validation.observation.reported_count
    if actual is None:
        return lines
    if not actual:
        lines.append("The MDOC file records no frames.")
        return lines

    # Defocus stats
    defocus_values = [
        v for section in tilt.sections
        if (v := float_or_none(section.metadata.get("Defocus"))) is not None
    ]
    if defocus_values:
        med = median(defocus_values)
        lo = min(defocus_values)
        hi = max(defocus_values)
        spread = hi - lo
        line = f"Defocus: median {med:+.2f} {MICROMETRE} (range {lo:+.2f} → {hi:+.2f}, spread {spread:.2f})"
        if abs(spread) > 1.5 and len(defocus_values) >= 5:
            line += "  ⚠ wide drift"
        lines.append(line)

    return lines


def mrc_metadata_lines(metadata: MrcMetadata | None) -> list[str]:
    """Body rows for a ``Metadata source`` section describing one MRC.

    Returns rows WITHOUT the leading section header so the caller can
    place them under whichever section heading is most appropriate
    (typically ``Metadata source`` in the new sectioned context panel).
    Returns an empty list when no metadata is available, so
    :func:`_emit_section` skips the section entirely.
    """

    if metadata is None:
        return []
    rows = [
        f"Dimensions: {dimensions_text(metadata)}",
        f"Frames: {display_value(metadata.nz)}",
        f"Data type: {mrc_mode_text(metadata.mode)}",
        f"Voxel size: {voxel_size_text(metadata.voxel_size)}",
        f"Extended header: {metadata.extended_header_type or 'none'}",
        f"Frames with parsed metadata: {len(metadata.frame_metadata)}",
        f"Tilt angles: {len(metadata.tilt_angles)} ({metadata.tilt_angle_source or 'unavailable'})",
    ]
    if metadata.warnings:
        rows.append(f"Parser warnings: {len(metadata.warnings)}")
    return rows


_MRC_MODE_LABELS = {
    0: "int8",
    1: "int16",
    2: "float32",
    3: "complex int16",
    4: "complex float32",
    6: "uint16",
    12: "float16",
}


def mrc_mode_text(mode: int | None) -> str:
    if mode is None:
        return NOT_RECORDED
    label = _MRC_MODE_LABELS.get(mode)
    return f"{mode} ({label})" if label else f"{mode} (unrecognised)"


def dimensions_text(metadata: MrcMetadata) -> str:
    """Format the MRC extents with a real multiplication sign and a unit."""

    parts = [display_value(metadata.nx), display_value(metadata.ny), display_value(metadata.nz)]
    return f"{' × '.join(parts)} px"


def voxel_size_text(value: tuple[float | None, float | None, float | None]) -> str:
    """Format the voxel extents, which MRC records in ångström.

    The unit was previously omitted entirely, so the panel showed the same
    physical quantity twice in different units with only one of them labelled
    (``Pixel size: 466.07 nm`` beside ``Voxel size: 4660.71 x ...``).
    """

    if all(item is None for item in value):
        return NOT_RECORDED
    parts = [NOT_RECORDED if item is None else f"{item:g}" for item in value]
    return f"{' × '.join(parts)} {ANGSTROM}"


def first_metadata(metadata: dict[str, Any]) -> Any:
    for key in sorted(metadata):
        if key.startswith("Atlas_") and key.endswith(".xml"):
            return metadata[key]
    for key in ("SearchMap.xml", "SearchMap.dm", "Atlas.dm", "Overview.xml"):
        if key in metadata:
            return metadata[key]
    return next(iter(metadata.values()), None) if metadata else None


def metadata_value(metadata: Any, key: str) -> str:
    value = find_first(metadata, key)
    if isinstance(value, dict):
        value = value.get("value")
    return display_value(value)


def magnification_value(metadata: Any) -> str:
    """The nominal magnification as text; a recorded zero reads "Not recorded".

    Tomography writes ``NominalMagnification`` as 0 for an atlas it never
    acquired. Zero is not a magnification, so it says what a missing value
    says. Counted files (tile images, tiles) keep their zeros.
    """

    text = metadata_value(metadata, "NominalMagnification")
    try:
        return NOT_RECORDED if float(text) == 0 else text
    except ValueError:
        return text


def common_magnification_value(metadata_values: list[Any]) -> str:
    """One magnification for several items, missing ones left out."""

    return common_text([magnification_value(metadata) for metadata in metadata_values])


def xml_pixel_size(metadata: Any) -> str:
    pixel_size = find_first(metadata, "pixelSize")
    value = _nested_numeric(pixel_size, "x")
    if value is None:
        return NOT_RECORDED
    return format_length_from_meters(value)


def common_xml_pixel_size(metadata_values: list[Any]) -> str:
    return common_text([xml_pixel_size(metadata) for metadata in metadata_values])


def _nested_numeric(value: Any, key: str) -> float | None:
    if not isinstance(value, dict):
        return None
    nested = value.get(key)
    if isinstance(nested, dict):
        numeric = nested.get("numericValue")
        if isinstance(numeric, int | float):
            return float(numeric)
    return None


def acquisition_setting_lines_for_scope(
    tilt_metadata: Iterable[dict[str, Any]],
    batch_metadata: Iterable[dict[str, Any]],
    *,
    include_unknown: bool = False,
) -> list[str]:
    tilt_metadata_list = list(tilt_metadata)
    batch_metadata_list = list(batch_metadata)
    lines: list[str] = []
    for label in ("Detector", SEARCH_SPOT_LABEL, ACQUISITION_SPOT_LABEL, "Probe mode"):
        value = scope_setting_summary(tilt_metadata_list, batch_metadata_list, label)
        if value in MISSING_WORDS and not include_unknown:
            continue
        lines.append(f"{label}: {value}")
    return lines


def acquisition_setting_lines(
    metadata_values: Iterable[dict[str, Any]],
    *,
    include_unknown: bool = False,
) -> list[str]:
    return acquisition_setting_lines_for_scope(metadata_values, (), include_unknown=include_unknown)


def scope_setting_summary(
    tilt_metadata: Iterable[dict[str, Any]],
    batch_metadata: Iterable[dict[str, Any]],
    label: str,
) -> str:
    tilt_metadata_list = list(tilt_metadata)
    batch_metadata_list = list(batch_metadata)
    if label in {LEGACY_SPOT_LABEL, ACQUISITION_SPOT_LABEL}:
        tilt_value = summarise_acquisition_setting(tilt_metadata_list, label, missing=NOT_RECORDED)
        if tilt_value != NOT_RECORDED:
            return tilt_value
        return summarise_acquisition_setting(batch_metadata_list, label, missing=NOT_RECORDED)
    if label == SEARCH_SPOT_LABEL:
        return summarise_acquisition_setting(batch_metadata_list, label, missing=NOT_RECORDED)
    return summarise_acquisition_setting(
        [*tilt_metadata_list, *batch_metadata_list],
        label,
        missing=NOT_RECORDED,
    )


def acquisition_setting_detail(metadata: dict[str, Any], label: str) -> str:
    value = acquisition_setting_value(metadata, label)
    if value is None:
        return NOT_RECORDED
    source = acquisition_setting_source(metadata, label)
    return f"{value} ({source})" if source else value


def tilt_pixel_size_text(tilt_series: TiltSeries, *, with_binning: bool = True) -> str:
    """The pixel size, with the original size and binning when it was binned.

    ``with_binning=False`` drops the "binning 2×" copy, for a page that has a
    Binning row of its own (the tilt series' Context, D9 V2.3). The Session
    summary has no such row and keeps it.
    """

    if tilt_series.pixel_size is None:
        return NOT_RECORDED
    if tilt_series.original_pixel_size and tilt_series.binning and tilt_series.binning > 1:
        binning = f", binning {tilt_series.binning}×" if with_binning else ""
        return (
            f"{tilt_series.pixel_size:g} {ANGSTROM_PER_PIXEL} "
            f"(original {tilt_series.original_pixel_size:g} {ANGSTROM_PER_PIXEL}{binning})"
        )
    return f"{tilt_series.pixel_size:g} {ANGSTROM_PER_PIXEL}"


def section_value_text(tilt_series: TiltSeries, key: str, unit: str | None = None) -> str:
    values = _numeric_section_values(tilt_series, key)
    if not values:
        return NOT_RECORDED
    suffix = f" {unit}" if unit else ""
    if len(set(values)) == 1:
        return f"{values[0]:g}{suffix}"
    return f"{min(values):g} to {max(values):g}{suffix}"


def _numeric_section_values(tilt_series: TiltSeries, key: str) -> list[float]:
    values: list[float] = []
    for section in tilt_series.sections:
        value = section.metadata.get(key)
        if isinstance(value, int | float):
            values.append(float(value))
    return values


def tilt_increment_text(tilt_series: TiltSeries) -> str:
    return increment_text(_numeric_section_values(tilt_series, "TiltAngle"))


def increment_text(recorded: Iterable[float]) -> str:
    """The median step between neighbouring angles, as recorded."""
    angles = sorted(recorded)
    increments = [round(abs(next_angle - angle), 2) for angle, next_angle in zip(angles, angles[1:]) if next_angle != angle]
    if not increments:
        return UNKNOWN
    return format_tilt_angle(median(increments))


def combined_tilt_range_text(tilt_series: list[TiltSeries]) -> str:
    ranges = [tilt.tilt_range for tilt in tilt_series if tilt.tilt_range is not None]
    if not ranges:
        return UNKNOWN
    return angle_range_text(
        (min(item[0] for item in ranges), max(item[1] for item in ranges))
    )


def common_tilt_increment(tilt_series: list[TiltSeries]) -> str:
    return common_text([tilt_increment_text(tilt) for tilt in tilt_series], missing=UNKNOWN)


def common_tilt_pixel_size(tilt_series: list[TiltSeries]) -> str:
    return common_text([tilt_pixel_size_text(tilt) for tilt in tilt_series])


def common_binning(tilt_series: list[TiltSeries]) -> str:
    return common_text([binning_text(tilt.binning) for tilt in tilt_series])


def common_section_value(tilt_series: list[TiltSeries], key: str, unit: str | None = None) -> str:
    return common_text([section_value_text(tilt, key, unit) for tilt in tilt_series])


def target_defocus_range_text(tilt_series: list[TiltSeries]) -> str:
    values = [tilt.target_defocus for tilt in tilt_series if tilt.target_defocus is not None]
    return format_target_defocus_values(values, missing=NOT_RECORDED)

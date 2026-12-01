"""Shared display formats with distinct compact and long duration policies."""
from __future__ import annotations

import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any
from tomography_session_browser.domain.display_names import NOT_RECORDED
from tomography_session_browser.domain.models import TiltSeries
from tomography_session_browser.domain.units import ANGSTROM_PER_PIXEL, DEGREE, NANOMETRE_PER_PIXEL
from tomography_session_browser.services.timeline_service import parse_datetime


def path_text(path: Path | None) -> str:
    return str(path) if path is not None else "not found"


def format_length_from_meters(value: float) -> str:
    angstrom = value * 1e10
    if angstrom < 100:
        return f"{angstrom:.2f} {ANGSTROM_PER_PIXEL}"
    nm = value * 1e9
    if nm < 1000:
        return f"{nm:.2f} {NANOMETRE_PER_PIXEL}"
    return f"{value:.3g} m"


#: A value the app cannot work out from data it has (Group B of T12).
UNKNOWN = "unknown"

#: Both missing-value words; a summary of several values leaves them out.
MISSING_WORDS = frozenset({NOT_RECORDED, UNKNOWN})


def display_value(value: Any) -> str:
    if value is None:
        return NOT_RECORDED
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


def number_text(value: float | None, unit: str | None = None) -> str:
    if value is None:
        return NOT_RECORDED
    suffix = f" {unit}" if unit else ""
    return f"{value:g}{suffix}"


def sentences(*parts: str) -> str:
    """The non-empty ``parts`` as one text: a lone part has no full stop, several have one each.

    The rule for tooltips and toasts (Q-DL-1): "Show the 3 captures of this
    tomogram", but "Show the 3 captures of this tomogram. Snapshots need
    recovery." Write each part without its full stop; one that has one keeps
    only one. A part that ends with "?", "!" or "…" keeps its own mark, and a
    lone part that is already two sentences ends with a full stop.
    """

    kept = [part.strip() for part in parts if part and part.strip()]
    if not kept:
        return ""
    if len(kept) == 1 and not _NEXT_SENTENCE.search(kept[0]):
        return kept[0][:-1] if kept[0].endswith(".") and not kept[0].endswith("..") else kept[0]
    return " ".join(part if part.endswith((".", "?", "!", "…")) else part + "." for part in kept)


#: A full stop, "?" or "!" that a further sentence follows.
_NEXT_SENTENCE = re.compile(r"[.?!](?=\s+[A-Z0-9“\"'(])")


def two_decimals(value: float) -> str:
    """``value`` to at most two decimals, trailing zeros removed: "-40.01", "12", "6.77".

    No "+" on positive values; a value that rounds to zero is "0", never "-0".
    """

    text = f"{round(value, 2):.2f}".rstrip("0").rstrip(".")
    return "0" if text in {"-0", ""} else text


def short_count(count: int) -> str:
    """A count in at most four characters up to 99,499: "999", "1.2k", "9.9k", "12k".

    Under 1,000 the count is exact. To 9,949 it has one decimal ("1k" for
    1,000 to 1,049); from 9,950 it is whole thousands, rounded half up. The
    caller shows the exact count elsewhere (a tooltip, an accessible name).
    """

    if count < 1000:
        return f"{count:,}"
    if count < 9950:
        return f"{count / 1000:.1f}".removesuffix(".0") + "k"
    return f"{(count + 500) // 1000:,}k"


def format_tilt_angle(angle: float) -> str:
    """A tilt angle as recorded, to at most two decimals, with its degree sign.

    Every tilt angle on the screen uses it, and so do the PDF's tilt ranges:
    "-40.01°", "12°", "-0.02°"; a value that rounds to zero is "0°", never
    "-0°". The PDF tilt table has the degree sign in its heading and uses
    ``two_decimals``."""

    return f"{two_decimals(angle)}{DEGREE}"


def angle_range_text(value: tuple[float, float] | None) -> str:
    """Format a tilt range the way the validation section already does.

    The degree sign attaches to both endpoints (``-60° to 60°``) rather than
    trailing the pair, so the Summary and Validation blocks of the same
    context panel read identically.
    """

    if value is None:
        return NOT_RECORDED
    return f"{format_tilt_angle(value[0])} to {format_tilt_angle(value[1])}"


def binning_text(value: int | None) -> str:
    return f"{value}×" if value is not None else NOT_RECORDED


def common_text(values: list[str], *, missing: str = NOT_RECORDED) -> str:
    """One text for several values; missing words are left out, ``missing`` when all are."""
    useful = [value for value in values if value not in MISSING_WORDS]
    if not useful:
        return missing
    unique = set(useful)
    numeric_values = [
        (number, value)
        for value in unique
        if (number := _leading_number(value)) is not None
    ]
    if len(numeric_values) == len(unique):
        ordered = [value for _, value in sorted(numeric_values, key=lambda item: (item[0], item[1]))]
    else:
        ordered = sorted(unique, key=str.casefold)
    if len(ordered) == 1:
        return ordered[0]
    return f"{ordered[0]} to {ordered[-1]}"


def _leading_number(value: str) -> float | None:
    match = re.match(
        r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)",
        value.replace(",", ""),
    )
    if match is None:
        return None
    try:
        return float(match.group(1))
    except ValueError:
        return None


_DISPLAY_TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M:%S"


_FRACTIONAL_SECONDS_RE = re.compile(r"\.(\d{7,})")


def format_timestamp(value: Any) -> str:
    """Render a parsed or raw acquisition timestamp consistently.

    Tomography 5 writes full-precision ISO strings such as
    ``2026-03-19T13:52:11.3176724+11:00``. Shown verbatim they were the only
    place in the app using ``T`` separators, seven fractional digits, and a
    timezone offset that the panel then truncated mid-value. Anything that
    will not parse is passed through unchanged rather than hidden.
    """

    if value is None or value == "":
        return NOT_RECORDED
    if isinstance(value, datetime):
        return value.strftime(_DISPLAY_TIMESTAMP_FORMAT)

    text = str(value).strip()
    # Deliberately *not* ``parse_datetime``: that normalises to UTC for
    # sorting, which would display a 13:52 local acquisition as 02:52. The
    # wall-clock time the microscope recorded is what the reviewer wants.
    candidate = text.replace("T", " ", 1)
    match = _FRACTIONAL_SECONDS_RE.search(candidate)
    if match is not None:
        # ``fromisoformat`` accepts 3 or 6 fractional digits; Tomography 5
        # writes 7.
        candidate = candidate[: match.start(1) + 6] + candidate[match.end(1) :]
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        return text
    return parsed.strftime(_DISPLAY_TIMESTAMP_FORMAT)


def series_duration_seconds(tilt_series: TiltSeries) -> float | None:
    start = parse_datetime(tilt_series.acquisition_time_start)
    end = parse_datetime(tilt_series.acquisition_time_end)
    if start is None or end is None:
        return None
    return max((end - start).total_seconds(), 0)


def format_duration_long(seconds: float | None) -> str:
    if seconds is None:
        return NOT_RECORDED
    minutes, second = divmod(int(round(seconds)), 60)
    hours, minute = divmod(minutes, 60)
    if hours:
        return f"{hours}h {minute}m {second}s"
    if minute:
        return f"{minute}m {second}s"
    return f"{second}s"


def format_duration_between(start: datetime, end: datetime) -> str | None:
    """Human-readable ``Δ days, hours, minutes`` between two timestamps.

    Negative or zero deltas return ``None`` so the caller can omit the
    suffix entirely. Days / hours / minutes that are zero are dropped from
    the output, except the smallest non-zero unit always renders. For very
    short windows we fall back to "less than a minute".
    """

    if end <= start:
        return None
    total_seconds = int((end - start).total_seconds())
    days, remainder = divmod(total_seconds, 86_400)
    hours, remainder = divmod(remainder, 3_600)
    minutes = remainder // 60
    parts: list[str] = []
    if days:
        parts.append(f"{days} day" + ("s" if days != 1 else ""))
    if hours:
        parts.append(f"{hours} hour" + ("s" if hours != 1 else ""))
    if minutes:
        parts.append(f"{minutes} minute" + ("s" if minutes != 1 else ""))
    if not parts:
        return "less than a minute"
    if len(parts) == 1:
        return parts[0]
    if len(parts) == 2:
        return f"{parts[0]} and {parts[1]}"
    return f"{parts[0]}, {parts[1]} and {parts[2]}"


def format_duration_compact(seconds: float) -> str:
    total_seconds = int(round(seconds))
    minutes, secs = divmod(total_seconds, 60)
    hours, mins = divmod(minutes, 60)
    if hours:
        return f"{hours}h {mins:02d}m"
    if mins:
        return f"{mins}m {secs:02d}s"
    return f"{secs}s"


#: Characters a shared name prefix may end on, so it never splits a token.
NAME_PREFIX_BOUNDARIES = "_- ."

#: Shortest shared prefix worth dropping from a set of names.
MIN_SHARED_PREFIX_CHARS = 4


def shared_name_prefix(names: list[str], *, min_remainder: int = 2) -> str:
    """The leading words every name in a list shares, e.g. ``SearchMap_``.

    Cut back to a word boundary so the prefix never splits a token such as a
    date (``SearchMap_202603`` becomes ``SearchMap_``). Empty when the list is
    too small, the prefix is too short to be worth dropping, or dropping it
    would leave some name with fewer than ``min_remainder`` characters. A list
    row keeps ``violet_1`` whole; the status band, which names batch positions
    in a few pixels, accepts ``1``.
    """

    distinct = {name for name in names if name}
    if len(distinct) < 2:
        return ""
    common = os.path.commonprefix(sorted(distinct))
    cut = max(common.rfind(boundary) for boundary in NAME_PREFIX_BOUNDARIES)
    prefix = common[: cut + 1] if cut >= 0 else ""
    if len(prefix) < MIN_SHARED_PREFIX_CHARS:
        return ""
    if any(len(name) - len(prefix) < min_remainder for name in distinct):
        return ""
    return prefix

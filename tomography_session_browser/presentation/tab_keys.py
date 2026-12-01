"""The window's tabs, by identity.

A ``TabKey`` is its tab's label: ``TabKey.SEARCH_MAP == "Search map"``, so it
can replace a label string anywhere without changing a lookup, a saved
setting or a snapshot. Use it where a string names a tab (a lookup, a
destination, a comparison); text that merely reads like a tab's name, such as
a title or a header, stays a string.
"""
from __future__ import annotations

from enum import StrEnum
from collections.abc import Mapping


class TabKey(StrEnum):
    SESSION = "Session"
    ATLAS = "Atlas"
    OVERVIEW = "Overview"
    SEARCH_MAP = "Search map"
    SEARCH = "Search"
    BATCH_POSITION = "Batch position"
    TILT_SERIES = "Tilt series"
    TOMOGRAMS = "Tomograms"


#: The image tabs, in hierarchy order: every tab but the Session dashboard.
VIEWER_TAB_KEYS: tuple[TabKey, ...] = tuple(key for key in TabKey if key not in (TabKey.SESSION, TabKey.TOMOGRAMS))


def available_tab_keys(counts: Mapping[str, int], *, has_sources: bool,
                       processing_only: bool = False) -> frozenset[TabKey]:
    """An unloaded workspace offers Summary; loaded empty scopes keep recovery views."""
    if not has_sources:
        return frozenset((TabKey.SESSION,))
    if processing_only:
        # A project that holds tilt stacks also shows them.
        stacks = (TabKey.TILT_SERIES,) if counts.get(TabKey.TILT_SERIES, 0) else ()
        return frozenset((TabKey.SESSION, *stacks, TabKey.TOMOGRAMS))
    acquisition_tabs = VIEWER_TAB_KEYS[1:]
    if counts.get(TabKey.ATLAS, 0) > 0 and all(counts.get(key, 0) == 0 for key in acquisition_tabs):
        return frozenset((TabKey.SESSION, TabKey.ATLAS, TabKey.TOMOGRAMS)) if counts.get(TabKey.TOMOGRAMS, 0) else frozenset((TabKey.SESSION, TabKey.ATLAS))
    return frozenset(TabKey)

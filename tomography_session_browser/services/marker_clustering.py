from __future__ import annotations

import bisect
from dataclasses import dataclass
import hashlib
from typing import Iterable, Sequence

import numpy as np

from tomography_session_browser.services.atlas_marker_style import cluster_diameter_dp
from tomography_session_browser.services.batch_position_status import worst_status


CLUSTER_RADIUS_PX = 30.0
MAX_ATLAS_ZOOM = 8.0
# Clustering stays active at the maximum zoom so truly coincident members can
# still open the member popup.  This threshold is deliberately just above the
# user-visible ceiling.
NO_CLUSTER_ABOVE_ZOOM = MAX_ATLAS_ZOOM + 0.001
MIN_CLUSTER_SIZE = 2
ZOOM_DEBOUNCE_MS = 24
SEARCH_MAP_FOOTPRINT_MIN_SCREEN_PX = 48.0
SEARCH_MAP_TILE_MIN_SCREEN_PX = 24.0
PER_EXPOSURE_MIN_SCREEN_PX = 24.0


@dataclass(frozen=True, slots=True)
class ClusterInput:
    id: str
    x: float
    y: float
    status: str


@dataclass(frozen=True, slots=True)
class MarkerCluster:
    member_ids: tuple[str, ...]
    centroid_scene: tuple[float, float]
    status: str
    status_counts: tuple[tuple[str, int], ...]
    bounds_scene: tuple[float, float, float, float]

    @property
    def is_cluster(self) -> bool:
        return len(self.member_ids) >= MIN_CLUSTER_SIZE

    @property
    def diameter_px(self) -> float:
        return cluster_diameter_dp(len(self.member_ids))


@dataclass(frozen=True, slots=True)
class MergeTree:
    """The nested grouping of one marker set, in scene units.

    Built by merging the two closest groups, centroid to centroid, again and
    again; a tie goes to the group with the smallest member id. ``ids`` are
    the members in id order. Merge ``k`` joins the groups whose smallest
    members are ``ids[pairs[k][0]]`` and ``ids[pairs[k][1]]`` at
    ``heights[k]``. A merge is never lower than the merges it contains, so
    the heights never fall and two cuts always nest: a zoom in only splits
    groups, and a zoom out only joins them.
    """

    ids: tuple[str, ...]
    heights: tuple[float, ...]
    pairs: tuple[tuple[int, int], ...]

    def level(self, scale: float, radius_px: float = CLUSTER_RADIUS_PX) -> int:
        """How many merges hold at ``scale``: those with height x scale <= ``radius_px``."""

        scale = abs(float(scale))
        return bisect.bisect_right(self.heights, radius_px, key=lambda height: height * scale)

    def groups(self, level: int) -> tuple[tuple[str, ...], ...]:
        """The groups after the first ``level`` merges: members in id order, groups by their first member."""

        owner = list(range(len(self.ids)))
        for first, second in self.pairs[:level]:
            owner[second] = first
        members: dict[int, list[str]] = {}
        for index, member_id in enumerate(self.ids):
            root = index
            while owner[root] != root:
                root = owner[root]
            owner[index] = root
            members.setdefault(root, []).append(member_id)
        return tuple(tuple(group) for _root, group in sorted(members.items()))


def _distances(xs: np.ndarray, ys: np.ndarray, x, y) -> np.ndarray:
    # One formula everywhere, so equal distances compare equal and ties stay ties.
    dx = xs - x
    dx *= dx
    dy = ys - y
    dy *= dy
    dx += dy
    return np.sqrt(dx, out=dx)


def merge_tree(markers: Iterable[ClusterInput]) -> MergeTree:
    """Build the :class:`MergeTree` of ``markers``. Deterministic for any input order.

    Each group keeps its nearest neighbour, so a merge looks again only from
    the merged group and from the groups whose nearest it took: about 40 ms
    for 1,000 positions. A merged-away group moves to infinity.
    """

    ordered = sorted(markers, key=lambda marker: marker.id)
    ids = tuple(marker.id for marker in ordered)
    count = len(ids)
    if count < 2:
        return MergeTree(ids, (), ())
    xs = np.array([marker.x for marker in ordered], dtype=np.float64)
    ys = np.array([marker.y for marker in ordered], dtype=np.float64)
    initial = _distances(xs[None, :], ys[None, :], xs[:, None], ys[:, None])
    np.fill_diagonal(initial, np.inf)
    nearest = initial.argmin(axis=1)
    nearest_distance = initial[np.arange(count), nearest]
    del initial
    sizes = [1.0] * count
    floor = [0.0] * count
    heights: list[float] = []
    pairs: list[tuple[int, int]] = []
    for _merge in range(count - 1):
        # The first smallest row, then its first smallest column: the pair
        # with the smallest member ids wins a tie.
        first = int(nearest_distance.argmin())
        second = int(nearest[first])
        distance = float(nearest_distance[first])
        first, second = min(first, second), max(first, second)
        height = max(distance, floor[first], floor[second])
        heights.append(height)
        pairs.append((first, second))
        total = sizes[first] + sizes[second]
        x = (float(xs[first]) * sizes[first] + float(xs[second]) * sizes[second]) / total
        y = (float(ys[first]) * sizes[first] + float(ys[second]) * sizes[second]) / total
        xs[first], ys[first] = x, y
        sizes[first] = total
        floor[first] = height
        xs[second] = ys[second] = nearest_distance[second] = np.inf
        nearest[second] = -1
        row = _distances(xs, ys, x, y)
        row[first] = np.inf
        # Groups whose nearest was one of the pair look again; the others
        # take the new group if it is nearer, or as near with a smaller id.
        stale = (nearest == first) | (nearest == second)
        stale[first] = False
        closer = (row < nearest_distance) | ((row == nearest_distance) & (nearest > first))
        nearest[closer] = first
        nearest_distance[closer] = row[closer]
        own = int(row.argmin())
        nearest[first] = own
        nearest_distance[first] = row[own]
        rows = np.flatnonzero(stale)
        if rows.size:
            lookup = np.arange(rows.size)
            again = _distances(xs[None, :], ys[None, :], xs[rows, None], ys[rows, None])
            again[lookup, rows] = np.inf
            found = again.argmin(axis=1)
            nearest[rows] = found
            nearest_distance[rows] = again[lookup, found]
    return MergeTree(ids, tuple(heights), tuple(pairs))


def cluster_markers(
    markers: Iterable[ClusterInput],
    *,
    scale: float,
    logical_zoom: float,
    radius_px: float = CLUSTER_RADIUS_PX,
    no_cluster_above_zoom: float = NO_CLUSTER_ABOVE_ZOOM,
    tree: MergeTree | None = None,
) -> tuple[MarkerCluster, ...]:
    """Group marker centres by the nested rule at ``scale`` (screen pixels per scene unit).

    Groups are the cut of the markers' :class:`MergeTree` where a merge's
    height x scale <= ``radius_px``, so the grouping at one scale never swaps
    members with the grouping at another. A caller that caches ``tree`` (for
    the same markers) passes it in. Above ``no_cluster_above_zoom`` every
    marker stands alone. A cluster depends on the scale only through its
    members: its centroid and bounds are in scene units.
    """

    ordered = sorted(markers, key=lambda marker: marker.id)
    by_id = {marker.id: marker for marker in ordered}
    if logical_zoom >= no_cluster_above_zoom:
        groups: tuple[tuple[str, ...], ...] = tuple((marker.id,) for marker in ordered)
    else:
        if tree is None or tree.ids != tuple(by_id):
            tree = merge_tree(ordered)
        groups = tree.groups(tree.level(abs(scale), radius_px))

    results: list[MarkerCluster] = []
    for member_ids in groups:
        group = [by_id[member_id] for member_id in member_ids]
        statuses = [marker.status for marker in group]
        unique_statuses = sorted(set(statuses))
        counts = tuple((status, statuses.count(status)) for status in unique_statuses)
        xs = [marker.x for marker in group]
        ys = [marker.y for marker in group]
        results.append(
            MarkerCluster(
                member_ids=member_ids,
                centroid_scene=(sum(xs) / len(xs), sum(ys) / len(ys)),
                status=worst_status(statuses),
                status_counts=counts,
                bounds_scene=(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)),
            )
        )
    return tuple(results)


def marker_set_fingerprint(markers: Sequence[ClusterInput]) -> str:
    digest = hashlib.sha256()
    for marker in sorted(markers, key=lambda item: item.id):
        digest.update(
            f"{marker.id}\0{marker.x:.8f}\0{marker.y:.8f}\0{marker.status}\n".encode("utf-8")
        )
    return digest.hexdigest()


def screen_extent_visible(
    width: float,
    height: float,
    *,
    screen_scale: float,
    threshold_px: float,
    use_short_edge: bool = False,
) -> bool:
    extent = min(abs(width), abs(height)) if use_short_edge else max(abs(width), abs(height))
    return extent * max(screen_scale, 0.0) >= threshold_px

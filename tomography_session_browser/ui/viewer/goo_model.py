"""The droplets of an Atlas regroup, as plain state: no Qt.

A regroup under the nested grouping rule (``services/marker_clustering``) is
only splits (one glyph becomes several) and joins (several become one). Each
moving glyph is a droplet with a place, a speed and a size:

- A split: each child starts where the parent is drawn, with the parent's
  speed, and lands on its glyph. The parent shrinks away where it stood, held
  to each child by a bridge until the bridge snaps.
- A join: each old glyph flows from where it is drawn into a growing anchor at
  the new glyph.
- A droplet that must split or join again while it moves continues from its
  drawn place and speed (a cubic Hermite run). Nothing is dismissed and
  restarted. From rest, the same run starts slowly (an eased start).
- A run's time follows the zoom speed and is fixed when the run opens.
- The real glyph a droplet becomes fades in over the last part of its run,
  as the droplet fades out; an old glyph cross-fades out as its droplet comes in.
- Above the droplet budget, the groups farthest from the pointer cross-fade.
- When the camera knows where its motion stops, a run lands at most a set time
  after the motion is 99 % done, and a change in the last part of the travel
  opens early (``Lead``).

Places are in scene units and speeds in scene units a second; radii are in
pixels on screen; times are in seconds on the model's own clock, which only
``step`` moves.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Iterable
from dataclasses import dataclass, field
import math

Point = tuple[float, float]


@dataclass(frozen=True, slots=True)
class GooBlob:
    """One drawn batch glyph: a leaf or a cluster, at its scene position."""

    key: str
    members: tuple[str, ...]
    x: float
    y: float
    radius: float
    #: What colour it is: a status word, or a colouring key.
    status: Hashable


@dataclass(frozen=True, slots=True)
class GooParams:
    """The motion's numbers (``ui/motion/tokens.py`` holds the values)."""

    #: A run's time at a zoom speed of ``fast_speed`` or more, and at ``slow_speed`` or less.
    shortest_ms: float
    longest_ms: float
    #: Zoom speeds, |d ln scale / dt| a second.
    slow_speed: float
    fast_speed: float
    #: A bridge's waist, as a share of the smaller diameter, before it pinches.
    waist: float
    #: A bridge snaps when the centres are this many summed radii apart.
    reach: float
    #: Where in a run the real glyph starts to fade in.
    reveal_from: float
    #: An old glyph and its droplet cross-fade over this time.
    crossfade_ms: float
    #: Each further droplet of a group opens this much later, up to ``stagger_max`` steps.
    stagger_ms: float
    stagger_max: int
    #: Above this many droplets at once, the groups farthest from the pointer cross-fade.
    budget: int
    #: How long such a cross-fade takes.
    budget_fade_ms: float
    #: A change in this last share of a motion's remaining travel opens when the rest is done.
    lead: float
    #: Every run lands at most this long after the motion is 99 % done; the second after a fast zoom.
    land_ms: float
    land_fast_ms: float


def smooth(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return t * t * (3.0 - 2.0 * t)


def duration_for(speed: float, params: GooParams) -> float:
    """A run's time in seconds for a zoom ``speed``: long when slow, short when fast."""

    if speed <= params.slow_speed:
        ms = params.longest_ms
    elif speed >= params.fast_speed:
        ms = params.shortest_ms
    else:
        share = (speed - params.slow_speed) / (params.fast_speed - params.slow_speed)
        ms = params.longest_ms + share * (params.shortest_ms - params.longest_ms)
    return max(0.02, ms / 1000.0)


class ZoomSpeed:
    """The peak zoom speed of the motion so far, from the scale at each step.

    A pause of more than ``gap_s`` starts a new motion, and so does a reversal;
    ``start`` is the log scale where the motion began. ``reset`` drops the
    samples (a new image is another scale); ``shift`` moves them by a log
    scale (a finer level of the same image: the same view at another scale).
    """

    def __init__(self, gap_s: float = 0.15) -> None:
        self.gap_s = gap_s
        self.peak = 0.0
        self.start: float | None = None
        self._last: tuple[float, float] | None = None
        self._direction = 0

    def reset(self) -> None:
        self.peak = 0.0
        self.start = None
        self._last = None
        self._direction = 0

    def shift(self, log_delta: float) -> None:
        if self._last is not None:
            self._last = (self._last[0], self._last[1] + log_delta)
        if self.start is not None:
            self.start += log_delta

    def sample(self, now: float, scale: float) -> None:
        if scale <= 0.0:
            return
        log_scale = math.log(scale)
        last = self._last
        if last is None or now - last[0] > self.gap_s:
            self.peak = 0.0
            self._direction = 0
            self.start = log_scale
        elif now - last[0] > 1e-3:
            speed = (log_scale - last[1]) / (now - last[0])
            sign = (speed > 0.0) - (speed < 0.0)
            if sign and self._direction and sign != self._direction and abs(speed) > 0.05:
                self.peak = 0.0
                self.start = last[1]
            if sign:
                self._direction = sign
            self.peak = max(self.peak, abs(speed))
        else:
            return
        self._last = (now, log_scale)


class Lead:
    """Where to cut the grouping: at the scale now, or at the motion's end once it is nearly there.

    A change in the last ``share`` of the remaining log-scale travel opens
    when the rest is done, so it lands soon after the camera stops. The
    travel is counted from where the camera was when it got its end.
    """

    def __init__(self, share: float) -> None:
        self.share = share
        self._end: float | None = None
        self._from = 0.0

    def cut(self, log_scale: float, log_end: float | None) -> float:
        if log_end is None:
            self._end = None
            return log_scale
        if self._end is None or abs(log_end - self._end) > 1e-9:
            self._end, self._from = log_end, log_scale
        travel = log_end - self._from
        if abs(travel) < 1e-9 or (log_scale - self._from) / travel >= 1.0 - self.share:
            return log_end
        return log_scale


def seconds_until_near(value: float, velocity: float, target: float, stiffness: float, damping_ratio: float,
                       within: float, *, limit_s: float = 2.0) -> float:
    """How long a spring (as ``ui/motion/spring.py`` steps it) takes to come within ``within`` of its target."""

    damping = 2.0 * damping_ratio * math.sqrt(stiffness)
    h = 1.0 / 240.0
    t = 0.0
    while abs(value - target) > within and t < limit_s:
        velocity += (-stiffness * (value - target) - damping * velocity) * h
        value += velocity * h
        t += h
    return t


@dataclass(eq=False)
class Anchor:
    """The glyph a split leaves behind, or the one a join gathers into."""

    splits: bool
    pos: Point
    r0: float
    r1: float
    t0: float
    dur: float
    status: Hashable
    #: A join reveals this glyph.
    key: str | None = None
    #: It comes in over the cross-fade (an old glyph goes out as it does).
    fade_in: bool = False

    def progress(self, now: float) -> float:
        return min(1.0, max(0.0, (now - self.t0) / self.dur))

    def radius(self, now: float) -> float:
        return self.r0 + (self.r1 - self.r0) * smooth(self.progress(now))


@dataclass(eq=False)
class Droplet:
    """A droplet's run: a cubic Hermite from ``p0`` at speed ``v0`` to ``p1`` at rest."""

    ident: int
    members: frozenset[str]
    #: The glyph it becomes; None when a join absorbs it.
    target: str | None
    p0: Point
    v0: Point
    p1: Point
    r0: float
    r1: float
    status: Hashable
    t0: float
    dur: float
    anchor: Anchor
    regroup: int
    fade_in: bool = False

    def progress(self, now: float) -> float:
        return min(1.0, max(0.0, (now - self.t0) / self.dur))

    def pos(self, now: float) -> Point:
        s = self.progress(now)
        h00, h10, h01 = 2 * s**3 - 3 * s**2 + 1, s**3 - 2 * s**2 + s, -2 * s**3 + 3 * s**2
        return (h00 * self.p0[0] + h10 * self.v0[0] * self.dur + h01 * self.p1[0],
                h00 * self.p0[1] + h10 * self.v0[1] * self.dur + h01 * self.p1[1])

    def vel(self, now: float) -> Point:
        if now < self.t0:
            return self.v0
        if now >= self.t0 + self.dur:
            return (0.0, 0.0)
        s = self.progress(now)
        d00, d10, d01 = 6 * s**2 - 6 * s, 3 * s**2 - 4 * s + 1, -6 * s**2 + 6 * s
        return ((d00 * self.p0[0] + d01 * self.p1[0]) / self.dur + d10 * self.v0[0],
                (d00 * self.p0[1] + d01 * self.p1[1]) / self.dur + d10 * self.v0[1])

    def radius(self, now: float) -> float:
        return self.r0 + (self.r1 - self.r0) * smooth(self.progress(now))


@dataclass(eq=False)
class Fade:
    """A glyph shown by a cross-fade alone: an old one going (``out``) or a new one coming."""

    key: str
    t0: float
    dur: float
    out: bool
    #: Where an old glyph's opacity starts (it may have been fading in).
    start: float = 1.0

    def opacity(self, now: float) -> float:
        share = min(1.0, max(0.0, (now - self.t0) / self.dur))
        return self.start * (1.0 - share) if self.out else share


@dataclass(frozen=True, slots=True)
class Regroup:
    """One regroup the model has started, for read-outs."""

    index: int
    t: float
    splits: int
    joins: int
    droplets: int
    faded: int
    speed: float


@dataclass(frozen=True, slots=True)
class RegroupResult:
    """What a regroup gives back: the old glyphs that fade out, and its record (``None``: nothing changed)."""

    ghosts: set[str]
    record: Regroup | None = None


@dataclass(frozen=True, slots=True)
class Bridge:
    """A neck between two discs, in pixels: ten outline points, and its narrowest width."""

    points: tuple[Point, ...]
    waist: float
    touching: bool

    @property
    def connected(self) -> bool:
        return self.touching or self.waist >= 1.0


def bridge(c1: Point, r1: float, c2: Point, r2: float, params: GooParams) -> Bridge | None:
    """The bridge between two discs on screen, or None once it has snapped.

    The waist is a share of the smaller diameter; past touching it pinches as
    the discs part, and it snaps at ``params.reach`` summed radii. The outline
    runs ``p1a`` → (``k1a``) ``wa`` → (``k2a``) ``p2a``, across to ``p2b``, and back
    ``p2b`` → (``k2b``) ``wb`` → (``k1b``) ``p1b``, by quadratic curves.
    """

    dx, dy = c2[0] - c1[0], c2[1] - c1[1]
    d = math.hypot(dx, dy)
    small = min(r1, r2)
    if small <= 0.3:
        return None
    if d <= 1e-6 or d + small <= max(r1, r2):
        # One disc holds the other: they are one shape.
        return Bridge((), 2.0 * small, True)
    total = r1 + r2
    if d > params.reach * total:
        return None
    gap = d - total
    if gap <= 0.0:
        pinch, touching = 1.0, True
        axial = d * r1 / total
    else:
        span = max(1e-6, (params.reach - 1.0) * total)
        pinch, touching = max(0.0, 1.0 - (gap / span) ** 1.5), False
        axial = r1 + gap / 2.0
    waist = params.waist * 2.0 * small * pinch
    ux, uy = dx / d, dy / d
    nx, ny = -uy, ux
    stretch = d / total
    half = waist / 2.0

    def on(c: Point, r: float, toward: float, side: float) -> Point:
        theta = max(0.35, min(1.1, 1.1 - 0.35 * (stretch - 0.8)))
        theta = max(theta, math.asin(min(0.99, half / max(r, 1e-6))))
        return (c[0] + r * (math.cos(theta) * toward * ux + math.sin(theta) * side * nx),
                c[1] + r * (math.cos(theta) * toward * uy + math.sin(theta) * side * ny))

    def at(a: float, lateral: float) -> Point:
        return (c1[0] + a * ux + lateral * nx, c1[1] + a * uy + lateral * ny)

    def axial_of(q: Point) -> float:
        return (q[0] - c1[0]) * ux + (q[1] - c1[1]) * uy

    p1a, p1b = on(c1, r1, 1.0, 1.0), on(c1, r1, 1.0, -1.0)
    p2a, p2b = on(c2, r2, -1.0, 1.0), on(c2, r2, -1.0, -1.0)
    wa, wb = at(axial, half), at(axial, -half)
    k1a = at(axial_of(p1a) + 0.6 * (axial - axial_of(p1a)), half)
    k2a = at(axial_of(p2a) - 0.6 * (axial_of(p2a) - axial), half)
    k2b = at(axial_of(p2b) - 0.6 * (axial_of(p2b) - axial), -half)
    k1b = at(axial_of(p1b) + 0.6 * (axial - axial_of(p1b)), -half)
    return Bridge((p1a, k1a, wa, k2a, p2a, p2b, k2b, wb, k1b, p1b), waist, touching)


@dataclass
class _Change:
    splits: bool
    #: A split: the old glyph and its children. A join: the old glyphs and the new one.
    olds: list[GooBlob]
    news: list[GooBlob]
    anchor: Point

    @property
    def droplets(self) -> int:
        return len(self.news) if self.splits else len(self.olds)

    def points(self) -> list[Point]:
        return [self.anchor, *((b.x, b.y) for b in self.olds), *((b.x, b.y) for b in self.news)]

    def members(self) -> frozenset[str]:
        return frozenset(member for blob in self.olds for member in blob.members)


@dataclass
class GooModel:
    """The droplets, anchors and cross-fades of the regroups now running."""

    params: GooParams
    blobs: dict[str, GooBlob] = field(default_factory=dict)
    drops: list[Droplet] = field(default_factory=list)
    anchors: list[Anchor] = field(default_factory=list)
    fades: list[Fade] = field(default_factory=list)
    now: float = 0.0
    #: How many regroups the model has started, for the next one's index; it never goes back.
    regroup_count: int = 0
    _next_ident: int = 0

    @property
    def busy(self) -> bool:
        return bool(self.drops or self.anchors or self.fades)

    def settle(self, blobs: Iterable[GooBlob]) -> None:
        """Stop every run now: no droplet, anchor or fade, and ``blobs`` as the layout.

        The clock, the droplet ids and the regroup count go on, so neither
        an id nor an index comes back in the life of the model.
        """

        self.drops, self.anchors, self.fades = [], [], []
        self.blobs = {blob.key: blob for blob in blobs}

    def step(self, dt: float) -> None:
        self.now += max(0.0, dt)
        now = self.now
        self.drops = [d for d in self.drops if now < d.t0 + d.dur]
        live = {id(d.anchor) for d in self.drops}
        self.anchors = [a for a in self.anchors if now < a.t0 + a.dur or id(a) in live]
        self.fades = [f for f in self.fades if now < f.t0 + f.dur]

    def reveal(self, progress: float) -> float:
        start = self.params.reveal_from
        return smooth((progress - start) / max(1e-6, 1.0 - start))

    def glyph_opacity(self) -> dict[str, float]:
        """The opacity of each glyph of the current layout that is still coming in."""

        now = self.now
        out: dict[str, float] = {}
        for d in self.drops:
            if d.target is not None:
                out[d.target] = min(out.get(d.target, 1.0), self.reveal(d.progress(now)))
        for a in self.anchors:
            if not a.splits and a.key is not None:
                out[a.key] = min(out.get(a.key, 1.0), self.reveal(a.progress(now)))
        for f in self.fades:
            if not f.out:
                out[f.key] = min(out.get(f.key, 1.0), f.opacity(now))
        return out

    def ghost_opacity(self) -> dict[str, float]:
        """The opacity of each old glyph still fading out."""

        return {f.key: f.opacity(self.now) for f in self.fades if f.out}

    def end_time(self) -> float:
        ends = [d.t0 + d.dur for d in self.drops] + [a.t0 + a.dur for a in self.anchors]
        ends += [f.t0 + f.dur for f in self.fades]
        return max(ends, default=self.now)

    def progress(self) -> float:
        """How far the running regroups are, 0 to 1, by the time left (read-outs only)."""

        if not self.busy:
            return 1.0
        start = min([d.t0 for d in self.drops] + [a.t0 for a in self.anchors] + [f.t0 for f in self.fades])
        span = self.end_time() - start
        return 1.0 if span <= 0.0 else min(1.0, max(0.0, (self.now - start) / span))

    def _cross_in(self, t0: float) -> float:
        return min(1.0, (self.now - t0) / max(1e-6, self.params.crossfade_ms / 1000.0))

    def anchor_alpha(self, anchor: Anchor) -> float:
        """How opaque ``anchor`` is drawn now: a split's parent shrinks away; a join's fades as its glyph comes in."""

        progress = anchor.progress(self.now)
        fade = self._cross_in(anchor.t0) if anchor.fade_in else 1.0
        return fade * ((1.0 - smooth(progress)) if anchor.splits else (1.0 - self.reveal(progress)))

    def droplet_alpha(self, drop: Droplet) -> float:
        """How opaque ``drop`` is drawn now: 0 before a fading droplet opens; out as its glyph comes in."""

        fade = (self._cross_in(drop.t0) if self.now >= drop.t0 else 0.0) if drop.fade_in else 1.0
        return fade * (1.0 - self.reveal(drop.progress(self.now)))

    def regroup(
        self,
        new: Iterable[GooBlob],
        speed: float,
        *,
        visible: Callable[[Point], bool] = lambda _point: True,
        pointer: Point | None = None,
        finish_in: float | None = None,
    ) -> RegroupResult:
        """Move from the current layout to ``new``; returns the old glyphs that fade out, and the record.

        ``speed`` is the zoom's peak speed. A change with no point in view
        happens at once. Past the budget, the changes farthest from ``pointer``
        cross-fade instead of moving. ``finish_in`` is how long, in seconds,
        the camera takes to be 99 % done, when it knows: each run then lands
        within ``land_ms`` of that (``land_fast_ms`` after a fast zoom).
        """

        new_blobs = {blob.key: blob for blob in new}
        old = self.blobs
        shown = self.glyph_opacity()
        changes = self._changes(old, new_blobs)
        self.blobs = new_blobs
        if not changes:
            return RegroupResult(set())
        params = self.params
        dur = duration_for(speed, params)
        limit = None
        if finish_in is not None:
            land = params.land_fast_ms if speed >= params.fast_speed else params.land_ms
            limit = max(0.0, finish_in) + land / 1000.0
        self.regroup_count += 1
        index = self.regroup_count
        animated: list[_Change] = []
        faded: list[_Change] = []
        for change in changes:
            if any(visible(point) for point in change.points()):
                animated.append(change)
            else:
                self._drop_members(change.members())
        # The budget: the groups nearest the pointer move; the rest cross-fade.
        if pointer is not None:
            animated.sort(key=lambda c: math.dist(c.anchor, pointer))
        load = len(self.drops)
        moving: list[_Change] = []
        for change in animated:
            if load + change.droplets <= params.budget:
                moving.append(change)
                load += change.droplets
            else:
                faded.append(change)
        ghosts: set[str] = set()
        fade_s = params.budget_fade_ms / 1000.0
        for change in faded:
            self._drop_members(change.members())
            for blob in change.news:
                self.fades.append(Fade(blob.key, self.now, fade_s, out=False))
            for blob in change.olds:
                self.fades.append(Fade(blob.key, self.now, fade_s, out=True, start=shown.get(blob.key, 1.0)))
                ghosts.add(blob.key)
        cross_s = params.crossfade_ms / 1000.0
        for change in moving:
            run, step = self._timing(dur, change.droplets, limit)
            if change.splits:
                faded_in = self._split(change.olds[0], sorted(change.news, key=lambda b: b.key), run, index, step)
            else:
                faded_in = self._join(change.olds, change.news[0], run, index, step)
            for blob in change.olds:
                if blob.key in faded_in:
                    self.fades.append(Fade(blob.key, self.now, cross_s, out=True, start=shown.get(blob.key, 1.0)))
                    ghosts.add(blob.key)
        record = Regroup(
            index, self.now,
            sum(c.splits for c in moving), sum(not c.splits for c in moving),
            sum(c.droplets for c in moving), len(faded), speed,
        )
        return RegroupResult(ghosts, record)

    def rescale(self, ratio: float) -> None:
        """The same view on a finer (or coarser) level of the image: scene units times ``ratio``."""

        def scaled(point: Point) -> Point:
            return point[0] * ratio, point[1] * ratio

        self.blobs = {key: GooBlob(b.key, b.members, b.x * ratio, b.y * ratio, b.radius, b.status)
                      for key, b in self.blobs.items()}
        for d in self.drops:
            d.p0, d.v0, d.p1 = scaled(d.p0), scaled(d.v0), scaled(d.p1)
        for a in self.anchors:
            a.pos = scaled(a.pos)

    # -- the changes ---------------------------------------------------------------

    @staticmethod
    def _changes(old: dict[str, GooBlob], new: dict[str, GooBlob]) -> list[_Change]:
        old_of = {member: key for key, blob in old.items() for member in blob.members}
        splits: dict[str, list[GooBlob]] = {}
        changes: list[_Change] = []
        for blob in sorted(new.values(), key=lambda b: b.key):
            olds = sorted({old_of[m] for m in blob.members if m in old_of})
            if not olds:
                continue
            members = frozenset(blob.members)
            if len(olds) == 1:
                parent = old[olds[0]]
                if frozenset(parent.members) == members:
                    continue
                if members < frozenset(parent.members):
                    splits.setdefault(parent.key, []).append(blob)
                    continue
            changes.append(_Change(False, [old[key] for key in olds], [blob], (blob.x, blob.y)))
        for key, children in sorted(splits.items()):
            parent = old[key]
            changes.append(_Change(True, [parent], children, (parent.x, parent.y)))
        return changes

    def _ident(self) -> int:
        self._next_ident += 1
        return self._next_ident

    def _stagger(self, index: int, step: float | None = None) -> float:
        step = self.params.stagger_ms / 1000.0 if step is None else step
        return min(index, self.params.stagger_max) * step

    def _timing(self, dur: float, droplets: int, limit: float | None) -> tuple[float, float]:
        """A change's run time and stagger step, so that it lands within ``limit`` seconds when it can."""

        params = self.params
        step = params.stagger_ms / 1000.0
        steps = min(max(0, droplets - 1), params.stagger_max)
        if limit is None or dur + steps * step <= limit:
            return dur, step
        run = max(params.shortest_ms / 1000.0, min(dur, limit - steps * step))
        if steps and run + steps * step > limit:
            step = max(0.0, (limit - run) / steps)
        return run, step

    def _drop_of(self, members: frozenset[str]) -> Droplet | None:
        return next((d for d in self.drops if d.members == members and d.target is not None), None)

    def _join_anchor(self, key: str) -> Anchor | None:
        return next((a for a in self.anchors if not a.splits and a.key == key), None)

    def _remove(self, droplet: Droplet) -> None:
        self.drops = [d for d in self.drops if d is not droplet]

    def _drop_members(self, members: frozenset[str]) -> None:
        """End every run that carries any of ``members``: their glyphs show at once."""

        gone = [d for d in self.drops if d.members & members]
        self.drops = [d for d in self.drops if not d.members & members]
        orphaned = {id(d.anchor) for d in gone} - {id(d.anchor) for d in self.drops}
        self.anchors = [a for a in self.anchors if id(a) not in orphaned]

    def _split(self, parent: GooBlob, children: list[GooBlob], dur: float, index: int,
               step: float | None = None) -> set[str]:
        """Start a split; returns the old glyphs that must cross-fade out."""

        now = self.now
        span = dur + self._stagger(len(children) - 1, step)
        joining = self._join_anchor(parent.key)
        if joining is not None:
            # A reversal: the join is undone from where everything is now.
            incoming = [d for d in self.drops if d.anchor is joining]
            radius = joining.radius(now)
            anchor = Anchor(True, joining.pos, radius, radius * 0.35, now, span, joining.status)
            self.anchors = [a for a in self.anchors if a is not joining] + [anchor]
            # Each child starts from the incoming droplets that carry any of its
            # members. A regroup past a level gives one droplet several children
            # (CA9), so every incoming droplet ends here: none keeps the old anchor.
            self.drops = [d for d in self.drops if d.anchor is not joining]
            for i, child in enumerate(children):
                members = frozenset(child.members)
                mine = [d for d in incoming if d.members & members]
                if mine:
                    weights = [len(d.members & members) for d in mine]
                    pos = _weighted([d.pos(now) for d in mine], weights)
                    vel = _weighted([d.vel(now) for d in mine], weights)
                    r0 = max(d.radius(now) for d in mine)
                else:
                    pos, vel, r0 = joining.pos, (0.0, 0.0), min(child.radius, radius) * 0.85
                self.drops.append(Droplet(self._ident(), frozenset(child.members), child.key, pos, vel,
                                          (child.x, child.y), r0, child.radius, child.status,
                                          now + self._stagger(i, step), dur, anchor, index))
            return {parent.key}
        moving = self._drop_of(frozenset(parent.members))
        if moving is not None:
            pos, vel, radius = moving.pos(now), moving.vel(now), moving.radius(now)
            self._remove(moving)
            fade = False
        else:
            pos, vel, radius, fade = (parent.x, parent.y), (0.0, 0.0), parent.radius, True
        anchor = Anchor(True, pos, radius * 0.75, radius * 0.3, now, span, parent.status, fade_in=fade)
        self.anchors.append(anchor)
        for i, child in enumerate(children):
            self.drops.append(Droplet(self._ident(), frozenset(child.members), child.key, pos, vel,
                                      (child.x, child.y), min(child.radius, radius) * 0.85, child.radius,
                                      child.status, now + self._stagger(i, step), dur, anchor, index, fade_in=fade))
        return {parent.key}

    def _join(self, olds: list[GooBlob], new: GooBlob, dur: float, index: int,
              step: float | None = None) -> set[str]:
        """Start a join; returns the old glyphs that must cross-fade out."""

        now = self.now
        span = dur + self._stagger(len(olds) - 1, step)
        # The new glyph's disc comes in over the cross-fade, as the droplets flow to it.
        anchor = Anchor(False, (new.x, new.y), new.radius * 0.45, new.radius, now, span, new.status, key=new.key,
                        fade_in=True)
        self.anchors.append(anchor)
        end_radius = new.radius * 0.45
        for i, blob in enumerate(olds):
            t0 = now + self._stagger(i, step)
            joining = self._join_anchor(blob.key)
            moving = self._drop_of(frozenset(blob.members))
            if joining is not None:
                for d in [d for d in self.drops if d.anchor is joining]:
                    self._retarget(d, (new.x, new.y), end_radius, anchor, dur, index)
                self.anchors = [a for a in self.anchors if a is not joining]
                self.drops.append(Droplet(self._ident(), frozenset(blob.members), None, joining.pos, (0.0, 0.0),
                                          (new.x, new.y), joining.radius(now), end_radius, joining.status,
                                          t0, dur, anchor, index))
            elif moving is not None:
                self._retarget(moving, (new.x, new.y), end_radius, anchor, dur, index)
            else:
                self.drops.append(Droplet(self._ident(), frozenset(blob.members), None, (blob.x, blob.y),
                                          (0.0, 0.0), (new.x, new.y), blob.radius, end_radius, blob.status,
                                          t0, dur, anchor, index, fade_in=True))
        return {blob.key for blob in olds}

    def _retarget(self, d: Droplet, p1: Point, r1: float, anchor: Anchor, dur: float, index: int) -> None:
        now = self.now
        d.p0, d.v0, d.r0 = d.pos(now), d.vel(now), d.radius(now)
        d.p1, d.r1, d.t0, d.dur = p1, r1, now, dur
        d.anchor, d.target, d.fade_in, d.regroup = anchor, None, False, index


def _weighted(points: list[Point], weights: list[int]) -> Point:
    total = float(sum(weights)) or 1.0
    return (sum(p[0] * w for p, w in zip(points, weights)) / total,
            sum(p[1] * w for p, w in zip(points, weights)) / total)


__all__ = [
    "Anchor",
    "Bridge",
    "Droplet",
    "Fade",
    "GooBlob",
    "GooModel",
    "GooParams",
    "Lead",
    "Regroup",
    "RegroupResult",
    "ZoomSpeed",
    "bridge",
    "duration_for",
    "seconds_until_near",
    "smooth",
]

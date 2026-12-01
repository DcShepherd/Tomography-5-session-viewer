"""Tokens components for the motion."""
from __future__ import annotations
from dataclasses import dataclass
from PySide6.QtCore import QEvent, Qt


@dataclass(frozen=True, slots=True)
class SpringSpec:
    """Spring settings: stiffness (per unit mass) and damping ratio."""

    stiffness: float
    damping_ratio: float


MOTION_MICRO = SpringSpec(stiffness=500.0, damping_ratio=1.0)


MOTION_SMALL = SpringSpec(stiffness=380.0, damping_ratio=0.9)


MOTION_PANEL = SpringSpec(stiffness=700.0, damping_ratio=1.0)

# Lowest integer stiffness meeting the 16 ms timing gates in test_motion_timing.
# Branches and folds travel in pixels; docks use width-normalised travel.
MOTION_SECTION_OPEN = SpringSpec(stiffness=4977.0, damping_ratio=1.0)
MOTION_SECTION_CLOSE = SpringSpec(stiffness=11728.0, damping_ratio=1.0)
MOTION_DOCK_OPEN = SpringSpec(stiffness=1863.0, damping_ratio=1.0)
MOTION_DOCK_CLOSE = SpringSpec(stiffness=3859.0, damping_ratio=1.0)

def spring_for_settle(settle_ms: float) -> SpringSpec:
    """A critically damped spring (no overshoot) that settles in about ``settle_ms``.

    Board 7's mapping: the natural frequency is 10.5 / settle time, so the
    remaining travel, (1 + wt) e^-wt, is about 0.03 % at the settle time.
    """

    omega = 10.5 / (settle_ms / 1000.0)
    return SpringSpec(stiffness=omega * omega, damping_ratio=1.0)


#: The stacked Context's move between its own column and under a short list
#: (D9 V4.2, board 7). Starting values; the owner sets them in the feel test.
CONTEXT_MOVE_SETTLE_MS = 200
#: For this long after the last move (a glide, or a move at once), a change
#: moves at once, with the page (rule M2).
CONTEXT_MOVE_QUIET_MS = 1000
MOTION_CONTEXT_MOVE = spring_for_settle(CONTEXT_MOVE_SETTLE_MS)

PIXEL_SETTLE_DISTANCE = 0.5
PIXEL_SETTLE_VELOCITY = 20.0
BRANCH_REVEAL_MAX_ROWS = 24


MOTION_ZOOM = SpringSpec(stiffness=900.0, damping_ratio=1.0)


MOTION_SCROLL = SpringSpec(stiffness=700.0, damping_ratio=1.0)


DURATION_MICRO_MS = 110


DURATION_SMALL_MS = 180


DURATION_PANEL_MS = 240


DURATION_CAMERA_MS = 320

DURATION_MICRO_CLOSE_MS = 80
DURATION_SMALL_CLOSE_MS = 140


DURATION_CAMERA_MAX_MS = 640


DURATION_PULSE_MS = 650


#: Atlas batch markers budding apart or flowing together as a zoom regroups them
#: (``ui/viewer/goo_model.py``). A droplet's run takes ``GOO_LONGEST_MS`` after a
#: zoom of ``GOO_SLOW_SPEED`` or slower (|d ln scale / dt| a second; one wheel
#: notch peaks near 2) and ``GOO_SHORTEST_MS`` after one of ``GOO_FAST_SPEED`` or
#: faster (a flick), in a line between. The owner's trial (G0b, 26 November 2026).
GOO_SHORTEST_MS = 120
GOO_LONGEST_MS = 320
GOO_SLOW_SPEED = 2.0
GOO_FAST_SPEED = 5.0

#: A bridge's waist, as a share of the smaller droplet's diameter, and where it
#: snaps, in summed radii.
GOO_BRIDGE_WAIST = 0.35
GOO_BRIDGE_REACH = 2.4

#: Where in a run the real glyph starts to fade in; how long an old glyph and its
#: droplet cross-fade; each further droplet of a group opens later, up to 4 steps.
GOO_REVEAL_FROM = 0.6
GOO_CROSSFADE_MS = 90
GOO_STAGGER_MS = 12
GOO_STAGGER_MAX = 4

#: Above this many droplets at once, the groups farthest from the pointer
#: cross-fade over ``GOO_BUDGET_FADE_MS`` instead of moving.
GOO_MAX_DROPLETS = 120
GOO_BUDGET_FADE_MS = 100

#: A regroup in the last ``GOO_LEAD`` of a zoom's remaining travel opens when the
#: rest is done (G0b: 10 %). When the camera knows where it stops, every droplet
#: lands at most ``GOO_LAND_MS`` after the zoom is 99 % done, or
#: ``GOO_LAND_FAST_MS`` after a fast zoom (the goo plan's gate 4 allows 200 and 140).
GOO_LEAD = 0.1
GOO_LAND_MS = 150
GOO_LAND_FAST_MS = 110


STAGGER_MS = 25


STAGGER_MAX_ITEMS = 8


FRAME_INTERVAL_MS = 16


MAX_STEP_S = 0.05


INTERRUPTING_INPUT = frozenset(
    {
        QEvent.Type.MouseButtonPress,
        QEvent.Type.MouseButtonDblClick,
        QEvent.Type.KeyPress,
        QEvent.Type.Wheel,
        QEvent.Type.TouchBegin,
        QEvent.Type.NativeGesture,
    }
)


HOVER_EVENTS = frozenset({QEvent.Type.MouseMove, QEvent.Type.Leave, QEvent.Type.Hide})


WHEEL_MODIFIERS = (
    Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.AltModifier
)


PAGE_FADE_START_OPACITY = 0.6


THEME_REVEAL_MS = 560


THEME_REVEAL_FEATHER_PX = 36.0


THEME_REVEAL_FEATHER_RINGS = 4


THEME_REVEAL_GLOW_WIDTH_PX = 6.0


THEME_REVEAL_GLOW_ALPHA = 34


THEME_REVEAL_SETTLE_TURNS = 3


ANNULUS_BAND_PX = 24


CAMERA_PATH_RHO = 1.4


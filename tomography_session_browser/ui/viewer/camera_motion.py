"""Which eased motion moves a preview camera now, and where it stops (display only).

The camera has three motions with a known end: an eased wheel zoom, a
flight and a panel refit. The marker layer waits for the wheel and the refit
before it redraws at rest; the Atlas regroup reads where each one stops.
Reads the camera and changes nothing.
"""
from __future__ import annotations

from collections.abc import Callable
import math
from typing import TYPE_CHECKING, Literal

from tomography_session_browser.ui.viewer.goo_model import seconds_until_near

if TYPE_CHECKING:
    from tomography_session_browser.ui.viewer.preview_camera import PreviewCamera

CameraMotion = Literal["wheel", "flight", "refit"]


def active_motions(camera: PreviewCamera) -> tuple[CameraMotion, ...]:
    """The eased motions moving ``camera`` now: the wheel first, then a flight, then a refit."""

    motions: list[CameraMotion] = []
    if camera.wheel_zoom.is_animating and camera.wheel_anchor is not None:
        motions.append("wheel")
    if camera.flight_to is not None and camera.flight.is_animating:
        motions.append("flight")
    if camera.refit_to is not None and camera.refit_ease.is_animating:
        motions.append("refit")
    return tuple(motions)


def camera_end(camera: PreviewCamera, start_log: float | None) -> tuple[float, Callable[[], float | None]] | None:
    """Where the camera's motion stops (a log scale), and a function for how long until it is 99 % done.

    Known for an eased wheel zoom, a flight and a panel refit; ``None`` for
    anything else. ``start_log`` is where the motion began, for the 99 %.
    """

    motions = active_motions(camera)
    motion = motions[0] if motions else None
    if motion == "wheel":
        spring = camera.wheel_zoom
        scale = camera.transform_scale()
        if scale <= 0.0:
            return None
        # The spring runs in log zoom: the same steps as the log scale. Count from
        # the scale drawn now, not from Fit, which shrinks when scroll bars appear.
        end_log = math.log(scale) + max(0.0, spring.target) - max(0.0, spring.value)
        span = end_log - start_log if start_log is not None else spring.target - spring.value
        within = max(1e-4, 0.01 * abs(span))
        return end_log, lambda: seconds_until_near(spring.value, spring.velocity, spring.target,
                                                   spring.spec.stiffness, spring.spec.damping_ratio, within)
    if motion == "flight":
        flight, flight_to = camera.flight, camera.flight_to
        assert flight_to is not None
        return math.log(flight_to[0]), lambda: max(0.0, flight.duration_s - flight.elapsed)
    if motion == "refit" and camera.refit_from is not None:
        ease, refit_to = camera.refit_ease, camera.refit_to
        assert refit_to is not None
        end_log = math.log(refit_to[0])
        travel = end_log - math.log(camera.refit_from[0])
        # The refit eases its progress, 0 to 1; the log scale follows it in step.
        return end_log, lambda: seconds_until_near(ease.value, ease.velocity, 1.0, ease.spec.stiffness,
                                                   ease.spec.damping_ratio, 0.01 if travel else 1.0)
    return None


__all__ = ["CameraMotion", "active_motions", "camera_end"]

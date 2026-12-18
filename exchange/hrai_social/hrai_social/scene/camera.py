"""What TIAGo's head camera can see: a field of view, a range, and walls that hide what is behind them.

Ground truth instead of images (HRI-5 allows it for the simulator): a point is seen when it is inside the
camera's frustum and the straight line from the camera to it crosses no wall. Only walls block the view;
furniture and other objects do not (a stated simplification).

Angles: yaw about the vertical in the map frame, pitch positive up (as simulation/targets.head_angles).
"""
from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass

from hrai_social.scene.world_file import Box, Vec3

HFOV = math.radians(58)
VFOV = math.radians(45)
MAX_RANGE = 4.0


def _wrap(a: float) -> float:
    return (a + math.pi) % (2 * math.pi) - math.pi


def _segment_hits(a: Vec3, b: Vec3, box: Box) -> bool:
    """Slab test: does the segment a→b pass through the box?"""
    t0, t1 = 0.0, 1.0
    for i in range(3):
        d = b[i] - a[i]
        lo, hi = box.lo[i], box.hi[i]
        if abs(d) < 1e-12:
            if a[i] < lo or a[i] > hi:
                return False
            continue
        u, v = (lo - a[i]) / d, (hi - a[i]) / d
        if u > v:
            u, v = v, u
        t0, t1 = max(t0, u), min(t1, v)
        if t0 > t1:
            return False
    return True


@dataclass(frozen=True)
class Camera:
    position: Vec3
    yaw: float
    pitch: float
    hfov: float = HFOV
    vfov: float = VFOV
    max_range: float = MAX_RANGE

    @classmethod
    def looking_at(cls, position: Vec3, target: Vec3, **fov: float) -> Camera:
        dx, dy, dz = (t - p for t, p in zip(target, position))
        return cls(position, math.atan2(dy, dx), math.atan2(dz, math.hypot(dx, dy)), **fov)

    def in_view(self, point: Vec3) -> bool:
        dx, dy, dz = (q - p for q, p in zip(point, self.position))
        horizontal = math.hypot(dx, dy)
        if math.hypot(horizontal, dz) > self.max_range:
            return False
        if abs(_wrap(math.atan2(dy, dx) - self.yaw)) > self.hfov / 2:
            return False
        return abs(math.atan2(dz, horizontal) - self.pitch) <= self.vfov / 2

    def sees(self, point: Vec3, blockers: Iterable[Box]) -> bool:
        return self.in_view(point) and not any(_segment_hits(self.position, point, b) for b in blockers)

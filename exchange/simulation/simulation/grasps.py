"""Grasp poses for the objects of home.world, computed from their shapes (pure Python, no ROS).

A grasp is a pose of TIAGo's `gripper_grasping_frame` (PAL gripper), whose axes are:
  x  approach direction, from the wrist towards the fingertips;
  y  closing axis of the two fingers;
  z  across the width of the fingers.
Measured on the robot description: the fingers reach from 0.066 m behind the frame to 0.099 m in
front of it, the palm ends 0.022 m behind it, the fingers are 0.05 m wide, and each finger opens
0-0.045 m, so the gap between them is 0-0.09 m.

The kinds of grasp are those of the social layer (GraspType):
  side    the gripper comes horizontally from the robot's side and closes around the body of the
          object (for a container wider than the gripper, the tray, it pinches the nearest rim from above);
  handle  the same, around the handle; the fingertips stop before the body;
  top     the gripper comes down from above and closes around the top of the object (its knob if
          it has one).
`candidates()` returns several poses for one kind (approach angles, depths), best first. MoveIt keeps
the first one it can reach without collisions (tools/pick_check.py, simulation/arm.py).
"""
from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass, replace
from pathlib import Path

Vec = tuple[float, float, float]
Quat = tuple[float, float, float, float]  # x, y, z, w

MAX_GAP = 0.09            # m between the fingers, fully open
GAP_MARGIN = 0.004        # the closed fingers stop this much wider than the object (it is attached, not squeezed)
FINGER_FRONT = 0.099      # fingertips, in front of the grasping frame
PALM = 0.022              # the palm ends this much behind the grasping frame
FINGER_HALF_WIDTH = 0.025
CLEARANCE = 0.005         # between the gripper and what it must not touch
PRE_GRASP = 0.06          # the approach starts at least this far back along the approach direction,
PRE_CLEAR = 0.03          # and with the fingertips at least this far from the object
PALM_HALF_HEIGHT = 0.04   # the palm is taller than the fingers: half its height across the finger width
TOP_DEPTHS = (0.04, 0.025)  # how far the fingertips go below the top of the part, top grasp
SIDE_FAN = (0, 15, -15, 30, -30, 45, -45, 60, -60)            # deg around the robot's bearing
TOP_FAN = SIDE_FAN + (75, -75, 90, -90)
HANDLE_FAN = (0, 15, -15, 30, -30)                             # deg around the handle's direction
KINDS = ("side", "handle", "top")


# --- poses ------------------------------------------------------------------------------

def q_mul(a: Quat, b: Quat) -> Quat:
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz)


def q_conj(q: Quat) -> Quat:
    return (-q[0], -q[1], -q[2], q[3])


def q_rotate(q: Quat, v: Vec) -> Vec:
    x, y, z, _ = q_mul(q_mul(q, (v[0], v[1], v[2], 0.0)), q_conj(q))
    return (x, y, z)


def q_axis(axis: Vec, angle: float) -> Quat:
    s = math.sin(angle / 2)
    return (axis[0] * s, axis[1] * s, axis[2] * s, math.cos(angle / 2))


def q_rpy(roll: float, pitch: float, yaw: float) -> Quat:
    return q_mul(q_axis((0, 0, 1), yaw), q_mul(q_axis((0, 1, 0), pitch), q_axis((1, 0, 0), roll)))


def q_yaw(q: Quat) -> float:
    x, y, z, w = q
    return math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))


def add(a: Vec, b: Vec, k: float = 1.0) -> Vec:
    return (a[0] + k * b[0], a[1] + k * b[1], a[2] + k * b[2])


def dot(a: Vec, b: Vec) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def wrap(a: float) -> float:
    return math.atan2(math.sin(a), math.cos(a))


@dataclass(frozen=True)
class Pose:
    position: Vec
    orientation: Quat = (0.0, 0.0, 0.0, 1.0)

    def __mul__(self, other: Pose) -> Pose:
        return Pose(add(self.position, q_rotate(self.orientation, other.position)),
                    q_mul(self.orientation, other.orientation))

    def inverse(self) -> Pose:
        q = q_conj(self.orientation)
        p = q_rotate(q, self.position)
        return Pose((-p[0], -p[1], -p[2]), q)

    def apply(self, v: Vec) -> Vec:
        return add(self.position, q_rotate(self.orientation, v))


# --- shapes -----------------------------------------------------------------------------

@dataclass(frozen=True)
class Part:
    """A collision shape of a model. The parts in home.world are not rotated within their model."""
    name: str                 # collision name without "_c": cup, handle, pot, knob, ...
    kind: str                 # box | cylinder | sphere
    size: tuple[float, ...]   # box (x, y, z); cylinder (radius, length); sphere (radius,)
    offset: Vec               # centre in the model frame

    @property
    def height(self) -> float:
        return {"box": lambda s: s[2], "cylinder": lambda s: s[1], "sphere": lambda s: 2 * s[0]}[self.kind](self.size)

    def half_extent(self, angle: float) -> float:
        """Horizontal half extent along the direction `angle` of the model frame."""
        if self.kind != "box":
            return self.size[0]
        return (self.size[0] * abs(math.cos(angle)) + self.size[1] * abs(math.sin(angle))) / 2


def _floats(text: str | None, n: int) -> list[float]:
    values = [float(v) for v in text.split()] if text else []
    return (values + [0.0] * n)[:n]


def load_parts(world: Path | str) -> dict[str, tuple[Pose, list[Part]]]:
    """Model name -> (pose in the world file, collision parts), for every model of a world file."""
    models = {}
    for m in ET.parse(world).getroot().iter("model"):
        x, y, z, roll, pitch, yaw = _floats(m.findtext("pose"), 6)
        parts = []
        for col in m.iter("collision"):
            g = col.find("geometry")
            ox, oy, oz = _floats(col.findtext("pose"), 3)
            name = col.get("name", "").removesuffix("_c")
            if (box := g.find("box")) is not None:
                parts.append(Part(name, "box", tuple(_floats(box.findtext("size"), 3)), (ox, oy, oz)))
            elif (cyl := g.find("cylinder")) is not None:
                parts.append(Part(name, "cylinder", (float(cyl.findtext("radius")), float(cyl.findtext("length"))),
                                  (ox, oy, oz)))
            elif (sph := g.find("sphere")) is not None:
                parts.append(Part(name, "sphere", (float(sph.findtext("radius")),), (ox, oy, oz)))
        models[m.get("name")] = (Pose((x, y, z), q_rpy(roll, pitch, yaw)), parts)
    return models


# --- grasps -----------------------------------------------------------------------------

@dataclass(frozen=True)
class Grasp:
    obj: str
    kind: str      # side | handle | top
    part: str
    label: str     # for reports, e.g. "handle +15deg"
    pose: Pose     # gripper_grasping_frame, in the frame of the model pose given to candidates()
    approach: Vec  # unit vector, same frame
    gap: float     # between the fingers once closed on the object
    travel: float  # how far the fingertips go past the near surface of the part

    @property
    def pre_distance(self) -> float:
        return max(PRE_GRASP, self.travel + PRE_CLEAR)

    @property
    def pre_grasp(self) -> Pose:
        return Pose(add(self.pose.position, self.approach, -self.pre_distance), self.pose.orientation)


def _side_q(psi: float) -> Quat:
    return q_axis((0, 0, 1), psi)


def _top_q(psi: float) -> Quat:
    return q_mul(q_axis((0, 0, 1), psi), q_axis((0, 1, 0), math.pi / 2))


def _dir(psi: float) -> Vec:
    return (math.cos(psi), math.sin(psi), 0.0)


def _yaws(base: float, fan: tuple[int, ...], aligned: list[float] = ()) -> list[float]:
    """Approach yaws: those aligned with the part's axes first (if near `base`), then the fan."""
    near = sorted((a for a in aligned if abs(wrap(a - base)) <= math.radians(max(fan)) + 1e-9),
                  key=lambda a: abs(wrap(a - base)))
    out: list[float] = []
    for a in near + [base + math.radians(d) for d in fan]:
        if all(abs(wrap(a - b)) > math.radians(1) for b in out):
            out.append(wrap(a))
    return out


def candidates(obj: str, kind: str, model_pose: Pose, parts: list[Part], robot_xy: tuple[float, float]) -> list[Grasp]:
    """Gripper poses for grasping `obj` with `kind`, best first (empty if this kind does not fit the object).

    Poses are in the frame of `model_pose` (the world frame for a Gazebo model pose); `robot_xy` is the
    robot's position in the same frame, from which side and handle grasps must come.
    """
    if kind not in KINDS:
        raise ValueError(f"unknown grasp kind {kind!r} (known: {', '.join(KINDS)})")
    yaw_m = q_yaw(model_pose.orientation)
    handles = [p for p in parts if p.name == "handle"]
    knobs = [p for p in parts if p.name == "knob"]
    rims = [p for p in parts if p.name.startswith("rim")]
    bodies = [p for p in parts if p not in handles + knobs + rims]
    aligned = [wrap(yaw_m + k * math.pi / 2) for k in range(4)]

    def centre(p: Part) -> Vec:
        return model_pose.apply(p.offset)

    def ext(p: Part, angle: float) -> float:  # half extent along a world direction
        return p.half_extent(angle - yaw_m)

    def bearing(c: Vec) -> float:
        return math.atan2(c[1] - robot_xy[1], c[0] - robot_xy[0])

    def nearest_first(ps: list[Part]) -> list[Part]:
        return sorted(ps, key=lambda p: math.dist(centre(p)[:2], robot_xy))

    def side(p: Part) -> list[Grasp]:
        c = centre(p)
        bottom, top = c[2] - p.height / 2, c[2] + p.height / 2
        # Fingers at mid-height, but the palm (taller than the fingers) must clear the surface the object
        # stands on by 1 cm, and the fingers must still hold at least 1 cm of the object.
        h = min(max(c[2], bottom + PALM_HALF_HEIGHT + 0.01), top + FINGER_HALF_WIDTH - 0.01)
        b = bearing(c)
        out = []
        for psi in _yaws(b, SIDE_FAN, aligned if p.kind == "box" else []):
            gap = 2 * ext(p, psi + math.pi / 2)
            if gap + GAP_MARGIN > MAX_GAP:
                continue
            e = ext(p, psi)
            a = _dir(psi)
            depths = [e + CLEARANCE - PALM]                    # object against the palm
            if FINGER_FRONT - e - 0.02 > depths[0] + 0.005:
                depths.append(FINGER_FRONT - e - 0.02)         # fingertips 2 cm past the far side
            for i, d in enumerate(depths):
                out.append(Grasp(obj, "side", p.name,
                                 f"side {math.degrees(wrap(psi - b)):+.0f}deg{' shallow' if i else ''}",
                                 Pose(add((c[0], c[1], h), a, -d), _side_q(psi)), a, gap, FINGER_FRONT - d + e))
        return out

    def handle(p: Part) -> list[Grasp]:
        body = bodies[0] if bodies else None
        hc = centre(p)
        bc = centre(body) if body else hc
        outward = math.atan2(hc[1] - bc[1], hc[0] - bc[0])
        b = bearing(hc)
        out = []
        for psi in _yaws(wrap(outward + math.pi), HANDLE_FAN):
            if abs(wrap(psi - b)) > math.pi / 2:
                continue  # the robot is not on the handle's side
            gap = 2 * ext(p, psi + math.pi / 2)
            if gap + GAP_MARGIN > MAX_GAP:
                continue
            a = _dir(psi)
            # Fingertips stop CLEARANCE before the body (measured from the handle centre along a).
            tip = (dot(add(bc, hc, -1), a) - ext(body, psi) - CLEARANCE) if body else ext(p, psi)
            if tip < -ext(p, psi) + 0.01:
                continue  # the fingers would hold less than 1 cm of the handle
            out.append(Grasp(obj, "handle", p.name,
                             f"handle {math.degrees(wrap(psi - (outward + math.pi))):+.0f}deg",
                             Pose(add(hc, a, tip - FINGER_FRONT), _side_q(psi)), a, gap, tip + ext(p, psi)))
        return out

    def top(p: Part, name: str) -> list[Grasp]:
        c = centre(p)
        bottom, top_z = c[2] - p.height / 2, c[2] + p.height / 2
        b = bearing(c)
        tips: list[float] = []
        for depth in TOP_DEPTHS:
            z = max(top_z - depth, bottom + 0.004)
            if all(abs(z - t) > 0.003 for t in tips):
                tips.append(z)
        out = []
        for psi in _yaws(b, TOP_FAN, aligned if p.kind == "box" else []):
            gap = 2 * ext(p, psi + math.pi / 2)
            if gap + GAP_MARGIN > MAX_GAP:
                continue
            for i, z in enumerate(tips):
                out.append(Grasp(obj, name, p.name,
                                 f"{p.name if name != 'top' else 'top'} {math.degrees(wrap(psi - b)):+.0f}deg"
                                 f"{' shallow' if i else ''}",
                                 Pose((c[0], c[1], z + FINGER_FRONT), _top_q(psi)), (0.0, 0.0, -1.0), gap, top_z - z))
        return out

    if kind == "side":
        out = [g for p in nearest_first(bodies) for g in side(p)]
        if not out:
            # A container wider than the gripper (the tray): pinch its nearest rim from above.
            out = [g for p in nearest_first(rims) for g in top(p, "side")]
    elif kind == "handle":
        out = [g for p in nearest_first(handles) for g in handle(p)]
    else:
        out = [g for p in (knobs or nearest_first(bodies)) for g in top(p, "top")]
    # The gripper is symmetric: the same grasp turned by half a turn about the approach axis is another
    # wrist pose for IK (it is often the only reachable one on the far side of the arm).
    flip = q_axis((1, 0, 0), math.pi)
    return out + [replace(g, label=f"{g.label} flipped", pose=Pose(g.pose.position, q_mul(g.pose.orientation, flip)))
                  for g in out]

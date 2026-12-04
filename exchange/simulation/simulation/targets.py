"""Where a held object goes, and where the robot looks (pure Python, no ROS).

- `support_surface()`: the part of a model that things stand on (table top, counter block, tray plate).
- `resting_on()`: whether an object stands on a support (what is on the tray goes with it).
- `place_spots()`: poses for a held object on a support, within the arm's reach, clear of the other
  objects and of the support's rims.
- `place_gap()`, `palm_low()`: how high above a container to let go, so that the palm passes over its rims.
- `carry_spots()`, `handover_spots()`: where the held object goes for driving, and to hand it over.
- `turns()`: rotations about the vertical that keep the gripper's heading close to the direction it
  reaches in, so that IK finds a natural wrist pose.
- `gripper_for()`: the gripper pose that puts a held object at a given pose.
- `upright_box()`: the orientation constraint that keeps a held object upright while the gripper turns.
- `follows()`: whether a planned straight path keeps to its straight lines (no roll of the wrist on the way).
- `wrist_room()`: how far the wrist is from its limits and from lining up (grasps with room come first).
- `head_angles()`: pan and tilt of TIAGo's head to look at a point.

Poses are in the world frame unless said otherwise; shapes come from grasps.load_parts().
"""
from __future__ import annotations

import math

from simulation.grasps import (PALM, PALM_HALF_HEIGHT, Part, Pose, Vec, q_axis, q_conj, q_mul, q_rotate, q_yaw,
                               wrap)

PLACE_GAP = 0.01            # m, a placed object is let go this much above the surface
RIM_CLEAR = 0.01            # m, in a container, the palm passes this much over the rims when it lets go
# Footprints are circles around the object's origin that cover its handle, so they are generous: the
# spots only need a small clearance, and MoveIt checks the real shapes when it plans the place.
EDGE = 0.0                  # m, from the edge of the surface to the object's footprint
CLEAR = 0.01                # m, between the footprints of two objects
PLACE_STEP = 0.03           # m, grid of the place search
REACH = (0.40, 0.85)        # m, object origin from the robot centre (the gripper is nearer when it
                            # holds a handle)
REACH_BEARING = math.radians(70)
HANDOVER_GAP = 0.12         # m, between the offered object and the person's body
HANDOVER_HEIGHTS = (0.85, 0.95, 0.75)
# m, of the gripper from the robot centre: nearer, the arm is folded against its joint limits and cannot
# move back or up to let go (a mug held by the handle at 0.41 m).
HANDOVER_DISTANCES = (0.48, 0.44, 0.52, 0.56)
HANDOVER_BEARINGS = (0, 10, -10, 20, -20)  # deg around the direction of the person
BACK_TOWARDS = 0.3          # a handover pose whose backing off goes more than this towards the person is
                            # left out (back_towards). To Nonna or Luca: at most 0.16 with the first
                            # search's turns (up to 45 deg), up to 0.86 with 90 deg (test_targets)
# Where a held object goes for driving (its origin, in the robot frame): in front of the base on the
# arm's side (left), where IK finds the most wrist poses (measured with the bowl held from the side),
# and above the counter top (0.90 m), which the object passes over when the robot stops at the counter.
# Nearer to the torso the arm cannot hold an object upright.
CARRY = ((0.35, 0.35, 1.05), (0.45, 0.20, 1.05), (0.35, 0.35, 0.95), (0.45, 0.35, 1.05),
         (0.45, 0.20, 0.95), (0.55, 0.20, 1.05), (0.55, 0.05, 1.05))
# m: the carry spots this near the robot's centre are tried first. Carried 0.55 m out, straight ahead,
# the mug was struck while the robot drove up to the counter, and the base was spun round 130 deg.
CARRY_NEAR = 0.5
# m, the lowest point of a carried object once it is at the carry spot and raised for driving. Turning
# at the counter, the robot sweeps the object over the counter's front, where the tray stands: carried
# at 0.95 m, the mug pushed the tray 14 cm along the counter. 1.08 m is the teapot on the tray (with the
# lid's knob); 2 cm more, and 1 cm for the object hanging low in the gripper.
CARRY_CLEAR = 1.11
TURNS = (0, 15, -15, 30, -30, 45, -45, 60, -60, 90, -90, 180)  # deg
STRAIGHT_SLACK = (math.radians(20), 0.04)  # rad, m: a straight path may turn and move the gripper this
                                           # much more than the straight lines it follows
WRIST_LIMIT = 2.09          # rad, arm_5_joint and arm_7_joint (URDF)
WRIST_ROOM = 0.4            # rad, grasps whose wrist has at least this room come first (wrist_room)
PAN_LIMIT = 1.24            # rad, head_1_joint
TILT_LIMITS = (-0.98, 0.72)  # rad, head_2_joint (negative: down)


def footprint(parts: list[Part]) -> float:
    """Radius of a circle around the model origin that covers its parts, seen from above."""
    r = 0.0
    for p in parts:
        reach = math.hypot(p.size[0], p.size[1]) / 2 if p.kind == "box" else p.size[0]
        r = max(r, math.hypot(p.offset[0], p.offset[1]) + reach)
    return r


def _area(p: Part) -> float:
    return p.size[0] * p.size[1] if p.kind == "box" else math.pi * p.size[0] ** 2


def support_surface(parts: list[Part]) -> Part:
    """The widest part: what things stand on."""
    return max(parts, key=_area)


def surface_top(parts: list[Part]) -> float:
    s = support_surface(parts)
    return s.offset[2] + s.height / 2


def covers(p: Part, x: float, y: float, margin: float = 0.0) -> bool:
    """(x, y) in the model frame within the part's footprint grown by `margin`."""
    dx, dy = x - p.offset[0], y - p.offset[1]
    if p.kind == "box":
        return abs(dx) <= p.size[0] / 2 + margin and abs(dy) <= p.size[1] / 2 + margin
    return math.hypot(dx, dy) <= p.size[0] + margin


def resting_on(support: Pose, support_parts: list[Part], obj: Pose, obj_parts: list[Part],
               tolerance: float = 0.02) -> bool:
    """Whether `obj` stands on the support surface of `support` (its origin over the surface, its bottom
    within `tolerance` of the surface)."""
    local = support.inverse().apply(obj.position)
    s = support_surface(support_parts)
    bottom = obj.position[2] + min(p.offset[2] - p.height / 2 for p in obj_parts) - support.position[2]
    return covers(s, local[0], local[1]) and abs(bottom - surface_top(support_parts)) <= tolerance


def place_spots(support: Pose, support_parts: list[Part], radius: float, robot: Pose,
                others: list[tuple[Vec, float]], limit: int = 25, gap: float = PLACE_GAP) -> list[Vec]:
    """Positions (world) for the origin of an object of footprint `radius` standing on the support, in
    reach of the robot, clear of `others` (centre, radius) and of the parts of the support that rise above
    its surface (the tray's rims), `gap` above the surface (see place_gap). On a table, the spots nearest
    to 0.55 m in front of the robot come first. In a container (with rims) the corners come first, so that
    what is put in next still fits, the nearest corners first: the tray at the back of the counter is at
    the edge of the arm's reach."""
    s = support_surface(support_parts)
    top = surface_top(support_parts)
    walls = [p for p in support_parts if p is not s and p.offset[2] + p.height / 2 > top + 1e-6]
    margin = radius + EDGE
    hx, hy = (s.size[0] / 2, s.size[1] / 2) if s.kind == "box" else (s.size[0], s.size[0])
    yaw = q_yaw(robot.orientation)
    centre = support.apply((s.offset[0], s.offset[1], top))
    prefer = robot.apply((0.55, 0.0, 0.0))
    spots = []
    nx, ny = int((hx - margin) / PLACE_STEP), int((hy - margin) / PLACE_STEP)
    for i in range(-nx, nx + 1):
        for j in range(-ny, ny + 1):
            lx, ly = s.offset[0] + i * PLACE_STEP, s.offset[1] + j * PLACE_STEP
            if not covers(s, lx, ly, -margin):
                continue
            if any(covers(w, lx, ly, radius + 0.01) for w in walls):
                continue
            x, y, _ = support.apply((lx, ly, 0.0))
            d = math.hypot(x - robot.position[0], y - robot.position[1])
            if not REACH[0] <= d <= REACH[1]:
                continue
            if abs(wrap(math.atan2(y - robot.position[1], x - robot.position[0]) - yaw)) > REACH_BEARING:
                continue
            if any(math.hypot(x - c[0], y - c[1]) < radius + r + CLEAR for c, r in others):
                continue
            spots.append((x, y, support.position[2] + top + gap))
    rx, ry = robot.position[0], robot.position[1]
    if walls:
        spots.sort(key=lambda p: (-round(math.hypot(p[0] - centre[0], p[1] - centre[1]), 3),
                                  math.hypot(p[0] - rx, p[1] - ry)))
    else:
        spots.sort(key=lambda p: math.hypot(p[0] - prefer[0], p[1] - prefer[1]))
    return spots[:limit]


def palm_low(gripper: Pose) -> float:
    """Height (world) of the lowest point of the palm: PALM_HALF_HEIGHT below the grasping frame when the
    gripper is level (side and handle grasps), above it when the gripper points down (top grasp). The
    fingers are left out: they stand around the held object, within its footprint's clearance."""
    x = q_rotate(gripper.orientation, (1.0, 0.0, 0.0))
    z = q_rotate(gripper.orientation, (0.0, 0.0, 1.0))
    return gripper.position[2] - PALM * x[2] - PALM_HALF_HEIGHT * abs(z[2])


def place_gap(rims: float, palm_above: float) -> float:
    """How far above a support's surface to let go of an object: PLACE_GAP, or, on a container whose rims
    rise `rims` above its surface, enough for the palm (its lowest point `palm_above` the object's origin,
    see palm_low) to pass RIM_CLEAR over them. A mug held from the side has its palm 1.5 cm above its
    bottom: let go 1 cm above the tray, the palm hit the 4 cm rims in almost every pose near the corners."""
    if rims <= 0:
        return PLACE_GAP
    return max(PLACE_GAP, rims + RIM_CLEAR - palm_above)


def blocked_ahead(robot: Pose, models: dict[str, tuple[Pose, list[Part]]], distances=(0.35, 0.5, 0.65)) -> bool:
    """Whether one of `models` (pose, shapes) stands right in front of the robot, above 10 cm (not a flat
    dock): a table or the counter in front of their approach poses, also when Nav2 stopped a few cm short."""
    ahead = [robot.apply((d, 0.0, 0.0)) for d in distances]
    for pose, parts in models.values():
        local = pose.inverse()
        tall = [p for p in parts if p.offset[2] + p.height / 2 > 0.1]
        if any(covers(p, *local.apply(pt)[:2]) for p in tall for pt in ahead):
            return True
    return False


def heading(q) -> float:
    """Horizontal heading of a gripper orientation: of its approach axis (x) when that is not vertical,
    of its z axis otherwise (a grasp from above)."""
    x = q_rotate(q, (1.0, 0.0, 0.0))
    v = x if abs(x[2]) < 0.7 else q_rotate(q, (0.0, 0.0, 1.0))
    return math.atan2(v[1], v[0])


def turns(gripper_q, robot_xy: tuple[float, float], at: Vec) -> list[float]:
    """Rotations about the vertical (rad) for a held object moved to `at`: first the one that points the
    gripper the way the arm reaches (from the robot towards `at`), then around it."""
    toward = math.atan2(at[1] - robot_xy[1], at[0] - robot_xy[0])
    base = wrap(toward - heading(gripper_q))
    out: list[float] = []
    for d in TURNS:
        a = wrap(base + math.radians(d))
        if all(abs(wrap(a - b)) > math.radians(1) for b in out):
            out.append(a)
    return out


def turned(obj: Pose, at: Vec, angle: float) -> Pose:
    """The object at `at`, turned by `angle` about the vertical (it stays upright if it was)."""
    return Pose(at, q_mul(q_axis((0.0, 0.0, 1.0), angle), obj.orientation))


def gripper_for(obj: Pose, hold: Pose) -> Pose:
    """Gripper pose that puts the held object at `obj`; `hold` is the object in the gripper frame."""
    return obj * hold.inverse()


def upright_box(start_q, goal_q, tolerance: float):
    """MoveIt's orientation constraint (tolerances on the rotation vector, about the gripper's own axes)
    that keeps a held object upright while the gripper turns about the vertical from `start_q` to `goal_q`:
    (reference orientation, tolerances about x, y, z). The gripper turns freely about its axis nearest the
    vertical and by at most `tolerance` about the other two. A gripper tilted from the vertical turns about
    those two as well when it turns about the vertical: by up to half the turn times the tilt, from the
    reference half way, so they get that much more (else the goal itself breaks the constraint and OMPL
    gives up at once)."""
    v = q_rotate(q_conj(start_q), (0.0, 0.0, 1.0))      # the vertical, in the gripper frame
    turn = q_yaw(q_mul(goal_q, q_conj(start_q)))
    ref = q_mul(q_axis((0.0, 0.0, 1.0), turn / 2), start_q)
    tol = [tolerance + abs(turn) / 2 * abs(c) for c in v]
    tol[max(range(3), key=lambda i: abs(v[i]))] = math.pi + 0.01
    return ref, tuple(tol)


def angle_between(a, b) -> float:
    """Angle (rad) of the rotation from orientation `a` to `b`."""
    return 2 * math.acos(min(1.0, abs(sum(x * y for x, y in zip(a, b)))))


def travel(poses: list[Pose]) -> tuple[float, float]:
    """How much a gripper going through `poses` turns (rad) and moves (m), summed segment by segment."""
    pairs = list(zip(poses, poses[1:]))
    return (sum(angle_between(a.orientation, b.orientation) for a, b in pairs),
            sum(math.dist(a.position, b.position) for a, b in pairs))


def follows(asked: list[Pose], went: list[Pose], slack: tuple[float, float] = STRAIGHT_SLACK) -> bool:
    """Whether a planned straight path keeps to the straight lines through `asked` (the gripper's start
    first): along the trajectory (`went`, the gripper's poses at its points) the gripper turns and moves no
    more than they ask, within `slack` (rad, m). MoveIt's IK meets the asked poses only at the path's 1 cm
    steps; if it switches to another arm configuration between two of them, the joints move straight from
    one to the other and the gripper rolls over in between (a turn of 7 deg ran as a full roll of the
    wrist). Humble's move_group ignores the absolute jump thresholds of the request."""
    asked_turn, asked_dist = travel(asked)
    turn, dist = travel(went)
    return turn <= asked_turn + slack[0] and dist <= asked_dist + slack[1]


def on_segment(start: Pose, goal: Pose, tips: list[Pose], slack: tuple[float, float] = STRAIGHT_SLACK,
               off: float = 0.02) -> tuple[int, float]:
    """For a straight path from `start` to `goal` that does not follow it (see follows): how many of `tips`
    (the gripper's poses along the path, in order) come before the first one that leaves the segment (more
    than `off` from the line, or turned more than the segment asks so far plus slack[0]), and how far along
    the segment (0-1) the last of those is. Straight up from a wrist near its limits, the first 8 cm were
    fine and the wrist rolled over at about 9: the part before is still a way out."""
    d = tuple(b - a for a, b in zip(start.position, goal.position))
    length2 = sum(c * c for c in d)
    asked = angle_between(start.orientation, goal.orientation)
    kept, progress = 0, 0.0
    for tip in tips:
        v = tuple(b - a for a, b in zip(start.position, tip.position))
        turn = angle_between(start.orientation, tip.orientation)
        if length2 > 1e-12:
            s = max(0.0, min(1.0, sum(a * b for a, b in zip(v, d)) / length2))
        else:
            s = min(1.0, turn / asked) if asked > 1e-9 else 1.0
        if math.dist(v, tuple(s * c for c in d)) > off or turn > s * asked + slack[0]:
            break
        kept, progress = kept + 1, s
    return kept, progress


def tilt(q) -> float:
    """Angle (rad) of an orientation's z axis from the vertical: how far an object is from upright."""
    return math.acos(max(-1.0, min(1.0, q_rotate(q, (0.0, 0.0, 1.0))[2])))


def wrist_room(joints: dict[str, float]) -> float:
    """How far (rad) TIAGo's wrist is from where turning the gripper makes it roll over: arm_5 and arm_7
    from their limits, arm_6 from 0 (there arm_5 and arm_7 turn about the same axis). Grasped with arm_7 at
    its limit and arm_6 at 0.18, the mug could not be turned towards the carry pose without a full roll."""
    return min(WRIST_LIMIT - abs(joints.get("arm_5_joint", 0.0)), WRIST_LIMIT - abs(joints.get("arm_7_joint", 0.0)),
               abs(joints.get("arm_6_joint", WRIST_LIMIT)))


def carry_spots(robot: Pose) -> list[Vec]:
    return [robot.apply(p) for p in CARRY]


def handover_spots(robot: Pose, person: Vec, person_radius: float, hold: float = 0.0) -> list[Vec]:
    """Where to hold the object out to a person (its origin): in front of the robot towards the person, at
    a comfortable height, and at least HANDOVER_GAP from the person's body. `hold` is how far the object's
    origin is from the gripper, horizontally (a mug held by the handle): the object is that much further
    out than the gripper, whose distances are HANDOVER_DISTANCES."""
    rx, ry = robot.position[0], robot.position[1]
    dist = math.hypot(person[0] - rx, person[1] - ry)
    toward = math.atan2(person[1] - ry, person[0] - rx)
    out = []
    for h in HANDOVER_HEIGHTS:
        for d in (g + hold for g in HANDOVER_DISTANCES):
            for b in HANDOVER_BEARINGS:
                a = toward + math.radians(b)
                x, y = rx + d * math.cos(a), ry + d * math.sin(a)
                if math.hypot(person[0] - x, person[1] - y) < person_radius + HANDOVER_GAP:
                    continue
                if d > dist:
                    continue
                out.append((x, y, h))
    return out


def back_towards(gripper_q, at: Vec, person: Vec) -> float:
    """How much backing the gripper off along its approach axis, after letting go at `at`, moves it towards
    the person, seen from above: the component of the unit backward move along the direction from `at` to
    the person (-1 straight away from them, 1 straight at them). Offered from the side (a far turn), the open
    gripper would back into the person's space just after they took the object."""
    x = q_rotate(gripper_q, (1.0, 0.0, 0.0))
    ux, uy = person[0] - at[0], person[1] - at[1]
    n = math.hypot(ux, uy)
    return -(x[0] * ux + x[1] * uy) / n if n > 0.0 else 0.0


def head_angles(head: Vec, robot_yaw: float, target: Vec) -> tuple[float, float]:
    """(pan, tilt) of the head joints to look from `head` (world position of the head) at `target`.
    Clamped to the joint limits: a target behind the robot gets the nearest angle."""
    dx, dy, dz = target[0] - head[0], target[1] - head[1], target[2] - head[2]
    pan = wrap(math.atan2(dy, dx) - robot_yaw)
    tilt = math.atan2(dz, math.hypot(dx, dy))
    return (max(-PAN_LIMIT, min(PAN_LIMIT, pan)), max(TILT_LIMITS[0], min(TILT_LIMITS[1], tilt)))

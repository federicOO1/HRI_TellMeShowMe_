"""Where a held object goes (exchange/simulation/simulation/targets.py), checked on home.world without
a simulator: spots on the table, the counter and the tray, the carry pose, the handover point, the gaze.

Whether the arm reaches these poses is checked in Gazebo with the social node (see PROGRESS.md).
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

from hrai_social.scenario import LUCA, NONNA, build_world

SIM = Path(__file__).resolve().parents[2] / "simulation"
WORLD = SIM / "worlds" / "home.world"

pytestmark = pytest.mark.skipif(not (SIM / "simulation" / "targets.py").exists(),
                                reason="simulation package not present")

if (SIM / "simulation" / "targets.py").exists():
    sys.path.insert(0, str(SIM))
    from simulation import targets as t  # noqa: E402
    from simulation.grasps import Pose, candidates, load_parts, q_axis, q_rotate  # noqa: E402

SUPPORTS = ("kitchen_table", "kitchen_counter")


@pytest.fixture(scope="module")
def scene():
    return build_world(), load_parts(WORLD)


def robot_at(world, place: str) -> Pose:
    x, y, yaw = world.places[place].pose
    return Pose((x, y, 0.0), q_axis((0.0, 0.0, 1.0), yaw))


def others(world, models, exclude=()) -> list:
    return [(models[o][0].position, t.footprint(models[o][1])) for o in world.objects if o not in exclude]


def test_objects_rest_on_their_support_and_nothing_on_the_tray(scene):
    world, models = scene
    for obj in world.objects.values():
        pose, parts = models[obj.name]
        for support in SUPPORTS + ("tray",):
            if support == obj.name:
                continue
            sp, sparts = models[support]
            assert t.resting_on(sp, sparts, pose, parts) == (support == obj.location), (obj.name, support)


def test_the_mug_then_the_teapot_fit_on_the_tray(scene):
    """Interaction 4: the mug, then the teapot, go on the tray at the counter."""
    world, models = scene
    robot = robot_at(world, "kitchen_counter")
    tray_pose, tray_parts = models["tray"]
    rim = 0.01
    load = []
    for obj in ("blue_mug", "teapot"):
        r = t.footprint(models[obj][1])
        spots = t.place_spots(tray_pose, tray_parts, r, robot, others(world, models, ("tray", "blue_mug", "teapot")) + load)
        assert spots, f"no spot for the {obj} on the tray"
        x, y, z = spots[0]
        local = tray_pose.inverse().apply((x, y, z))
        assert abs(local[0]) <= 0.2 - rim - r + 1e-9 and abs(local[1]) <= 0.15 - rim - r + 1e-9, (obj, local)
        assert z == pytest.approx(tray_pose.position[2] + t.surface_top(tray_parts) + t.PLACE_GAP)
        placed = Pose(spots[0])
        assert t.resting_on(tray_pose, tray_parts, Pose((x, y, z - t.PLACE_GAP)), models[obj][1])
        load.append((placed.position, r))


def test_on_the_tray_the_palm_passes_over_the_rims(scene):
    """Interaction 4: with every side and handle grasp of the mug and the teapot, let go `place_gap` above
    the tray, the lowest point of the palm is RIM_CLEAR over the rims. On a table the gap stays PLACE_GAP."""
    world, models = scene
    tray_pose, tray_parts = models["tray"]
    rims = max(p.offset[2] + p.height / 2 for p in tray_parts) - t.surface_top(tray_parts)
    assert rims == pytest.approx(0.04)
    robot = robot_at(world, "kitchen_table")
    for obj in ("blue_mug", "teapot"):
        pose, parts = models[obj]
        for kind in ("side", "handle"):
            for g in candidates(obj, kind, pose, parts, robot.position[:2]):
                above = t.palm_low(g.pose) - pose.position[2]
                gap = t.place_gap(rims, above)
                assert gap >= t.PLACE_GAP
                assert gap + above >= rims + t.RIM_CLEAR - 1e-9, (obj, g.label)
                assert gap <= max(t.PLACE_GAP, rims + t.RIM_CLEAR) + 1e-9, (obj, g.label)
                assert t.place_gap(0.0, above) == t.PLACE_GAP


def test_palm_low_level_and_pointing_down():
    level = Pose((0.5, 0.0, 1.0), q_axis((0.0, 0.0, 1.0), 0.7))
    assert t.palm_low(level) == pytest.approx(1.0 - 0.04)
    down = Pose((0.5, 0.0, 1.0), q_axis((0.0, 1.0, 0.0), math.pi / 2))   # the fingers point down
    assert q_rotate(down.orientation, (1.0, 0.0, 0.0))[2] == pytest.approx(-1.0)
    assert t.palm_low(down) == pytest.approx(1.0 + 0.022)
    assert t.place_gap(0.04, 0.015) == pytest.approx(0.035)
    assert t.place_gap(0.04, 0.2) == t.PLACE_GAP


@pytest.mark.parametrize("support", SUPPORTS)
def test_every_object_can_be_put_back_on_its_support(scene, support):
    world, models = scene
    robot = robot_at(world, support)
    sp, sparts = models[support]
    top = sp.position[2] + t.surface_top(sparts)
    for obj in (o for o in world.objects.values() if o.location == support and o.name != "tray"):
        r = t.footprint(models[obj.name][1])
        rest = others(world, models, (obj.name,))
        spots = t.place_spots(sp, sparts, r, robot, rest)
        assert spots, f"no spot for the {obj.name} on the {support}"
        for x, y, z in spots:
            assert z == pytest.approx(top + t.PLACE_GAP)
            d = math.hypot(x - robot.position[0], y - robot.position[1])
            assert t.REACH[0] <= d <= t.REACH[1]
            assert all(math.hypot(x - c[0], y - c[1]) >= r + rr + t.CLEAR - 1e-9 for c, rr in rest)
            local = sp.inverse().apply((x, y, z))
            surf = t.support_surface(sparts)
            assert abs(local[0] - surf.offset[0]) <= surf.size[0] / 2 - r - t.EDGE + 1e-9
            assert abs(local[1] - surf.offset[1]) <= surf.size[1] / 2 - r - t.EDGE + 1e-9


def test_a_held_object_is_put_down_upright_where_asked(scene):
    """gripper_for() undoes the grasp: the object ends up where asked, still upright, turned as asked."""
    world, models = scene
    pose, parts = models["blue_mug"]
    x, y, _ = world.places["kitchen_table"].pose
    grasp = candidates("blue_mug", "handle", pose, parts, (x, y))[0]
    hold = grasp.pose.inverse() * pose
    assert t.gripper_for(pose, hold).position == pytest.approx(grasp.pose.position)
    target = t.turned(pose, (5.2, 2.45, 0.92), math.radians(40))
    g = t.gripper_for(target, hold)
    back = g * hold
    assert back.position == pytest.approx(target.position)
    assert q_rotate(back.orientation, (0.0, 0.0, 1.0)) == pytest.approx((0.0, 0.0, 1.0), abs=1e-9)


def test_the_first_turn_points_the_gripper_where_the_arm_reaches(scene):
    world, models = scene
    pose, parts = models["bowl"]
    robot = robot_at(world, "kitchen_table")
    grasp = candidates("bowl", "side", pose, parts, robot.position[:2])[0]
    at = (4.6, -0.2, 0.76)
    angle = t.turns(grasp.pose.orientation, robot.position[:2], at)[0]
    turned_q = t.turned(Pose((0, 0, 0), grasp.pose.orientation), at, angle).orientation
    toward = math.atan2(at[1] - robot.position[1], at[0] - robot.position[0])
    assert t.heading(turned_q) == pytest.approx(toward, abs=1e-6)


@pytest.mark.parametrize("person", [NONNA, LUCA])
@pytest.mark.parametrize("hold", [0.0, 0.14])   # an object held at its centre, a mug held by the handle
def test_handover_spots_keep_a_comfortable_distance(scene, person, hold):
    """The object stays clear of the person; the gripper (`hold` nearer than the object) at the distances
    the arm can reach and leave from."""
    world, models = scene
    robot = robot_at(world, world.people[person])
    ppose, pparts = models[person]
    radius = t.footprint(pparts)
    spots = t.handover_spots(robot, ppose.position, radius, hold)
    assert spots
    for x, y, z in spots:
        assert math.hypot(x - ppose.position[0], y - ppose.position[1]) >= radius + t.HANDOVER_GAP - 1e-9
        assert min(t.HANDOVER_DISTANCES) - 1e-9 <= math.hypot(x - robot.position[0], y - robot.position[1]) - hold \
            <= max(t.HANDOVER_DISTANCES) + 1e-9
        assert z in t.HANDOVER_HEIGHTS


def test_back_towards():
    """Backing off along the approach axis: straight at the person is 1, straight away -1, sideways 0."""
    at, person = (0.0, 0.0, 0.9), (1.0, 0.0, 0.0)
    assert t.back_towards(q_axis((0.0, 0.0, 1.0), 0.0), at, person) == pytest.approx(-1.0)
    assert t.back_towards(q_axis((0.0, 0.0, 1.0), math.pi), at, person) == pytest.approx(1.0)
    assert t.back_towards(q_axis((0.0, 0.0, 1.0), math.pi / 2), at, person) == pytest.approx(0.0, abs=1e-9)
    assert t.back_towards(q_axis((0.0, 0.0, 1.0), 0.0), person, person) == 0.0


@pytest.mark.parametrize("person", [NONNA, LUCA])
@pytest.mark.parametrize("hold", [0.023, 0.14])   # the bowl held from the side, a mug held by the handle
def test_only_the_wider_handover_search_has_poses_that_back_off_towards_the_person(scene, person, hold):
    """The first handover search (10 spots, turns up to 45 deg) never backs the open gripper off towards the
    person, so leaving those poses out changes nothing there; the wider one (every spot, turns up to 90 deg)
    has some, a small part of it."""
    world, models = scene
    robot = robot_at(world, world.people[person])
    ppose, pparts = models[person]
    grip = Pose(robot.apply((0.45, 0.20, 1.05)), robot.orientation)
    held = Pose((hold, 0.0, -0.05))
    obj = grip * held
    spots = t.handover_spots(robot, ppose.position, t.footprint(pparts), hold)

    def back(sp, n):
        return [t.back_towards(t.gripper_for(t.turned(obj, at, a), held).orientation, at, ppose.position)
                for at in sp for a in t.turns(grip.orientation, robot.position[:2], at)[:n]]
    first, wider = back(spots[:10], 6), back(spots, t.TURNS.index(180))
    assert max(first) < t.BACK_TOWARDS
    left_out = sum(b > t.BACK_TOWARDS for b in wider)
    assert 0 < left_out < len(wider) / 5


def _rotation_vector(q) -> tuple[float, float, float]:
    x, y, z, w = q if q[3] >= 0 else tuple(-c for c in q)
    n = math.sqrt(x * x + y * y + z * z)
    angle = 2 * math.atan2(n, w)
    return (0.0, 0.0, 0.0) if n < 1e-12 else (x / n * angle, y / n * angle, z / n * angle)


@pytest.mark.parametrize("tilt", [0, 4, 10])   # deg: grasps are level, the arm tilts them a little
@pytest.mark.parametrize("turn", [0, 40, 90, -120, 170])  # deg, about the vertical
def test_the_upright_constraint_lets_a_tilted_gripper_turn_about_the_vertical(tilt, turn):
    """MoveIt checks the rotation vector from the reference to the gripper, about the gripper's own axes,
    against the tolerances: every orientation on the way, the start and the goal included, passes, and an
    object tipped over does not."""
    from simulation.grasps import q_conj, q_mul
    start = q_mul(q_axis((0.0, 0.0, 1.0), 0.3), q_axis((0.0, 1.0, 0.0), math.radians(tilt)))
    goal = q_mul(q_axis((0.0, 0.0, 1.0), math.radians(turn)), start)
    ref, tol = t.upright_box(start, goal, 0.35)
    assert sum(1 for x in tol if x > math.pi) == 1
    for k in range(21):
        q = q_mul(q_axis((0.0, 0.0, 1.0), math.radians(turn) * k / 20), start)
        r = _rotation_vector(q_mul(q_conj(ref), q))
        assert all(abs(c) <= x + 1e-9 for c, x in zip(r, tol)), (k, r, tol)
    tipped = q_mul(q_axis((1.0, 0.0, 0.0), math.radians(60)), start)   # 60 deg off the vertical
    r = _rotation_vector(q_mul(q_conj(ref), tipped))
    assert any(abs(c) > x for c, x in zip(r, tol))


def test_a_straight_path_that_rolls_the_wrist_over_is_refused():
    """Seen in Gazebo: a straight path asked to turn the gripper 7 deg about the vertical ran arm_5 and arm_7
    from one joint limit to the other, and the teapot went upside down and back."""
    from simulation.grasps import q_mul
    start = Pose((0.5, 0.2, 0.9), q_axis((0.0, 0.0, 1.0), 0.3))
    goal = Pose((0.4, 0.35, 1.0), q_mul(q_axis((0.0, 0.0, 1.0), math.radians(7)), start.orientation))

    def at(k, roll=0.0, detour=0.0):
        p = tuple(a + (b - a) * k for a, b in zip(start.position, goal.position))
        q = q_mul(q_axis((0.0, 0.0, 1.0), math.radians(7) * k), start.orientation)
        return Pose((p[0], p[1], p[2] + detour * math.sin(math.pi * k)), q_mul(q, q_axis((1.0, 0.0, 0.0), roll)))

    ks = [i / 40 for i in range(41)]
    assert t.follows([start, goal], [at(k) for k in ks])
    assert t.follows([start, goal], [at(k) for k in ks[:20]])          # a partial path
    assert t.follows([start, goal], [at(k, roll=0.1 * math.sin(math.pi * k)) for k in ks])   # a small wobble
    assert not t.follows([start, goal], [at(k, roll=2 * math.pi * k) for k in ks])          # the wrist rolls over
    assert not t.follows([start, goal], [at(k, detour=0.1) for k in ks])                    # the arm swings out


def test_the_part_of_a_straight_path_before_the_wrist_rolls_over_is_kept():
    """Seen in Gazebo: straight up 11.6 cm from the released mug, the first 8 cm were straight, then the
    wrist rolled over. The retreat needs 8.6 cm: the straight part is kept, with how far it goes."""
    q = q_axis((0.0, 0.0, 1.0), 0.7)
    start, goal = Pose((0.5, 0.1, 0.8), q), Pose((0.5, 0.1, 0.916), q)
    straight = [Pose((0.5, 0.1, 0.8 + 0.01 * i), q) for i in range(1, 10)]                  # up to 9 cm
    rolling = [Pose((0.5 + 0.02 * i, 0.1, 0.9), q_axis((1.0, 0.0, 0.0), 0.5 * i)) for i in range(1, 6)]
    kept, progress = t.on_segment(start, goal, straight + rolling)
    assert kept == len(straight)
    assert progress * 0.116 == pytest.approx(0.09)
    assert t.on_segment(start, goal, rolling) == (0, 0.0)
    assert t.on_segment(start, goal, straight)[0] == len(straight)


def test_a_grasp_with_the_wrist_at_its_limit_comes_last():
    """The joints measured in Gazebo after the side grasp whose carry rolled the teapot over: arm_7 at its
    limit, arm_6 near 0. The same grasp turned half a turn about the approach axis has arm_7 near 1."""
    stuck = {"arm_5_joint": -0.286, "arm_6_joint": 0.182, "arm_7_joint": -2.074}
    assert t.wrist_room(stuck) < t.WRIST_ROOM
    assert t.wrist_room({"arm_5_joint": -0.286, "arm_6_joint": 0.9, "arm_7_joint": -2.074 + math.pi}) >= t.WRIST_ROOM
    assert t.wrist_room({"arm_5_joint": -0.286, "arm_6_joint": 0.1, "arm_7_joint": 1.0}) < t.WRIST_ROOM   # lined up


def test_carried_objects_are_raised_over_the_counter_load_and_stay_close_to_the_base(scene):
    """Turning at the counter, the robot sweeps the carried object over the counter's front, where the
    tray stands with the mug and the teapot on it (in Gazebo, carried at 0.95 m, the mug pushed the tray
    14 cm). The object hangs up to 1 cm low in the gripper."""
    world, models = scene
    height = lambda name: max(p.offset[2] + p.height / 2 for p in models[name][1])  # noqa: E731
    tray_pose, tray_parts = models["tray"]
    floor = tray_pose.position[2] + t.surface_top(tray_parts)
    on_tray = floor + max(height(o) for o in ("blue_mug", "red_mug", "teapot", "bowl"))
    on_counter = [models[n][0].position[2] + height(n) for n, o in world.objects.items()
                  if o.location == "kitchen_counter"]
    load = max([on_tray] + on_counter)
    assert load == pytest.approx(1.08)                 # the teapot on the tray, with the lid's knob
    assert t.CARRY_CLEAR - 0.01 >= load + 0.02         # how high a carried object is raised for driving
    robot = robot_at(world, "kitchen_table")
    for x, y, z in t.carry_spots(robot):               # where it goes first (the wrist has room there)
        assert z > 0.9 + 0.02
        assert math.hypot(x - robot.position[0], y - robot.position[1]) <= 0.6


def test_the_carry_spots_tried_first_are_near_the_body_on_the_arms_side():
    near = [p for p in t.CARRY if math.hypot(p[0], p[1]) <= t.CARRY_NEAR]
    assert len(near) >= 3 and {p[2] for p in near} == {0.95, 1.05}
    assert all(p[1] >= 0.2 for p in near)            # not across the robot's front


@pytest.mark.parametrize("place, blocked", [("kitchen_table", True), ("kitchen_counter", True),
                                            ("armchair", False), ("dock", False)])
def test_the_robot_steps_back_from_the_table_and_the_counter(scene, place, blocked):
    """Before driving off, RosRobot steps back from what stands right in front of it."""
    world, models = scene
    fixed = {n: m for n, m in models.items() if n not in world.objects and n != "walking_person"}
    assert t.blocked_ahead(robot_at(world, place), fixed) is blocked
    # Nav2 stops within a few cm of the approach pose: 10 cm short of it the answer is the same
    short = robot_at(world, place) * Pose((-0.10, 0.0, 0.0))
    assert t.blocked_ahead(short, fixed) is blocked


def test_head_angles():
    head = (0.0, 0.0, 1.2)
    assert t.head_angles(head, 0.0, (1.0, 0.0, 1.2)) == pytest.approx((0.0, 0.0))
    pan, tilt = t.head_angles(head, 0.0, (1.0, 1.0, 0.7))
    assert pan == pytest.approx(math.pi / 4) and tilt < 0
    pan, _ = t.head_angles(head, math.pi / 2, (1.0, 0.0, 1.2))   # robot facing +y, target on its right
    assert pan == pytest.approx(-math.pi / 2 if math.pi / 2 <= t.PAN_LIMIT else -t.PAN_LIMIT)
    pan, _ = t.head_angles(head, 0.0, (-1.0, 0.01, 1.2))         # behind: as far as the head turns
    assert pan == pytest.approx(t.PAN_LIMIT)

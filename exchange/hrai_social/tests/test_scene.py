"""The scene graph: what TIAGo's head camera sees of home.world, from ground-truth poses (hrai_social/scene/)."""
from __future__ import annotations

import math

import pytest

from hrai_social.scene.world_file import default_world_path, load_world, walls

WORLD = default_world_path()
pytestmark = pytest.mark.skipif(not WORLD.exists(), reason="simulation package not present")


@pytest.fixture(scope="module")
def models():
    return load_world(WORLD)


# --- the world file ---------------------------------------------------------------------------

def test_world_models_and_positions(models):
    assert "ground_plane" not in models
    assert models["blue_mug"].position == pytest.approx((4.6, 0.15, 0.75))
    assert models["luca"].position == pytest.approx((4.55, -0.75, 0.0))
    assert {"kitchen_table", "kitchen_counter", "armchair", "dock", "nonna", "walking_person"} <= set(models)


def test_walls_and_door_gap(models):
    ws = walls(models)
    assert len(ws) >= 6
    mid = [b for b in ws if abs(b.center[0] - 2.0) < 0.2]
    assert mid
    assert all(b.lo[1] >= 0.59 or b.hi[1] <= -0.59 for b in mid)   # the door: |y| < 0.6 is free


def test_table_top_is_under_the_mugs(models):
    assert models["kitchen_table"].top == pytest.approx(0.75, abs=0.05)


# --- the head camera --------------------------------------------------------------------------

from hrai_social.scene.camera import Camera  # noqa: E402


def test_frustum_and_range():
    cam = Camera((3.95, 0.0, 1.2), yaw=0.0, pitch=-0.3)
    assert cam.in_view((4.6, 0.15, 0.75))          # blue mug, from the table's approach pose
    assert not cam.in_view((4.55, -0.75, 1.0))     # Luca, ~51° to the side
    assert not cam.in_view((4.75, 2.5, 0.9))       # tray on the counter, ~72° to the side
    assert not Camera((0, 0, 1.2), 0.0, -0.3).in_view((4.6, 0.15, 0.75))   # 4.6 m: too far


def test_bearing_wraps_across_pi():
    cam = Camera((-1.5, 0.8, 1.2), yaw=2.4, pitch=-0.3)       # armchair approach pose
    assert cam.in_view((-2.2, 1.45, 1.0))                      # Nonna
    assert Camera((0, 0, 1.2), yaw=3.1, pitch=0.0).in_view((-2.0, -0.1, 1.2))   # bearing ≈ −3.09


def test_walls_block_the_view_but_not_the_door(models):
    ws = walls(models)
    assert not Camera.looking_at((0.5, 1.5, 1.2), (3.0, 1.5, 1.0)).sees((3.0, 1.5, 1.0), ws)
    assert Camera.looking_at((0.5, 0.0, 1.2), (3.0, 0.0, 1.0)).sees((3.0, 0.0, 1.0), ws)


# --- poses on the mock robot ------------------------------------------------------------------

from hrai_social.robot_api import MockRobot  # noqa: E402
from hrai_social.scenario import build_world  # noqa: E402
from hrai_social.scene.poses import PERSON_HEIGHT, MockPoses  # noqa: E402


def test_robot_camera_and_static_positions(models):
    robot = MockRobot(build_world())
    robot.navigate_to("kitchen_table")
    p = MockPoses(robot, models)
    cam = p.camera()
    assert cam.position == pytest.approx((3.95, 0.0, 1.2)) and cam.yaw == pytest.approx(0.0)
    assert cam.pitch == pytest.approx(-0.3)
    assert p.positions()["blue_mug"] == pytest.approx((4.6, 0.15, 0.75))
    assert p.positions()["robot"][:2] == pytest.approx((3.95, 0.0))


def test_gaze_points_the_camera_and_a_drive_resets_it(models):
    robot = MockRobot(build_world())
    robot.navigate_to("kitchen_table")
    robot.look_at("luca")
    p = MockPoses(robot, models)
    assert p.camera().in_view((4.55, -0.75, PERSON_HEIGHT))
    robot.navigate_to("kitchen_counter")
    assert robot.gaze is None and p.camera().yaw == pytest.approx(math.pi / 2)


def test_moved_person_as_gaze_target(models):
    world = build_world()
    world.people["luca"] = "armchair"
    robot = MockRobot(world)
    robot.navigate_to("dock")
    robot.look_at("luca")
    p = MockPoses(robot, models)
    luca = p.positions()["luca"]
    assert math.dist(luca[:2], (-2.2, 2.1)) == pytest.approx(0.6)          # beside the armchair
    assert math.dist(luca[:2], (-1.5, 0.8)) > 0.5                          # not where the robot stands
    assert p.camera().in_view((luca[0], luca[1], PERSON_HEIGHT))


def test_nested_carry_follows_the_chain(models):
    world = build_world()
    world.objects["blue_mug"].location = "tray"
    world.objects["teapot"].location = "tray"
    world.objects["tray"].location = "robot_gripper"
    world.robot_place = "armchair"
    pos = MockPoses(MockRobot(world), models).positions()
    assert pos["tray"][:2] == pytest.approx((-1.5, 0.8)) and pos["blue_mug"][:2] == pytest.approx((-1.5, 0.8))
    world.objects["tray"].location = "nonna"
    pos = MockPoses(MockRobot(world), models).positions()
    assert pos["teapot"][:2] == pytest.approx((-2.2, 1.45))


# --- the graph and its memory -----------------------------------------------------------------

from datetime import time  # noqa: E402

from hrai_social.scene.graph import Edge, SceneTracker  # noqa: E402


def track(models, place):
    world = build_world()
    robot = MockRobot(world)
    robot.navigate_to(place)
    return world, robot, SceneTracker(models)


def test_map_only_at_the_dock(models):
    world, robot, t = track(models, "dock")
    g = t.update(world, MockPoses(robot, models), turn=1)
    assert {n.kind for n in g.nodes.values()} == {"house", "room", "place", "robot"}
    assert all(n.state == "known" for n in g.nodes.values())
    assert Edge("living_room", "door", "kitchen") in g.edges
    assert Edge("kitchen_table", "in_room", "kitchen") in g.edges
    assert Edge("robot", "in_room", "living_room") in g.edges


def test_table_seen_with_relations(models):
    world, robot, t = track(models, "kitchen_table")
    g = t.update(world, MockPoses(robot, models), turn=1)
    assert {"blue_mug", "red_mug", "teapot", "bowl", "knife"} <= {i for i, n in g.nodes.items() if n.state == "seen"}
    assert "tray" not in g.nodes and "luca" not in g.nodes
    assert Edge("blue_mug", "on", "kitchen_table") in g.edges and Edge("blue_mug", "owned_by", "nonna") in g.edges
    robot.look_at("luca")
    g = t.update(world, MockPoses(robot, models), turn=2)
    assert g.nodes["luca"].state == "seen" and Edge("luca", "near", "kitchen_table") in g.edges


def test_seen_then_remembered(models):
    world, robot, t = track(models, "kitchen_table")
    world.clock = time(16, 30)
    t.update(world, MockPoses(robot, models), turn=3)
    robot.navigate_to("armchair")
    g = t.update(world, MockPoses(robot, models), turn=4)
    mug = g.nodes["red_mug"]
    assert mug.state == "remembered" and mug.last_seen == "16:30, turn 3"
    assert mug.position == pytest.approx((4.6, -0.15, 0.75))
    assert Edge("red_mug", "on", "kitchen_table") in g.edges
    assert g.nodes["nonna"].state == "seen"


def test_held_object_is_seen_and_held(models):
    world, robot, t = track(models, "kitchen_table")
    robot.execute(robot.plan_pick("bowl"))
    robot.navigate_to("armchair")
    g = t.update(world, MockPoses(robot, models), turn=1)
    assert g.nodes["bowl"].state == "seen" and Edge("bowl", "held_by", "robot") in g.edges


# --- rendering: text, markers, figure ---------------------------------------------------------

from hrai_social.scene.render import draw, graph_lines, marker_specs  # noqa: E402


def test_lines_and_markers(models):
    world, robot, t = track(models, "kitchen_table")
    g = t.update(world, MockPoses(robot, models), turn=1)
    lines = graph_lines(g)
    assert any("blue_mug" in line and "seen" in line and "on kitchen_table" in line for line in lines)
    specs = marker_specs(g)
    assert len({s.id for s in specs}) == len(specs)
    assert any(s.kind == "line" for s in specs) and any(s.text == "blue_mug" for s in specs)


def test_remembered_line_says_when(models):
    world, robot, t = track(models, "kitchen_table")
    world.clock = time(16, 30)
    t.update(world, MockPoses(robot, models), turn=3)
    robot.navigate_to("armchair")
    lines = graph_lines(t.update(world, MockPoses(robot, models), turn=4))
    assert any("red_mug" in line and "remembered (16:30, turn 3)" in line for line in lines)


def test_figure(models, tmp_path):
    world, robot, t = track(models, "kitchen_table")
    draw(t.update(world, MockPoses(robot, models), turn=1), tmp_path / "g.png")
    assert (tmp_path / "g.png").stat().st_size > 0


class Looking(MockPoses):
    """The mock robot's poses with the head pointed at a given point."""
    def __init__(self, robot, models, target):
        super().__init__(robot, models)
        self.target = target

    def camera(self):
        x, y, _ = self._robot_pose()
        return Camera.looking_at((x, y, self.head_height), self.target)


def test_a_memory_proved_wrong_is_dropped(models):
    world, robot, t = track(models, "kitchen_table")
    robot.look_at("luca")
    t.update(world, MockPoses(robot, models), turn=1)
    world.people["luca"] = "armchair"
    g = t.update(world, Looking(robot, models, (4.0, 1.5, 0.5)), turn=2)     # looking elsewhere
    assert g.nodes["luca"].state == "remembered"
    g = t.update(world, Looking(robot, models, (4.55, -0.75, PERSON_HEIGHT)), turn=3)   # at the empty spot
    assert "luca" not in g.nodes and not g.edges_of("luca")


def test_look_toward_a_point_points_the_camera(models):
    robot = MockRobot(build_world())
    robot.navigate_to("kitchen_table")
    robot.look_toward((4.95, 1.0, 1.2))
    assert MockPoses(robot, models).camera().yaw == pytest.approx(math.pi / 4)
    assert robot.log[-1] == "look_toward 5.0,1.0,1.2"


def test_look_toward_stops_at_the_head_pan_limit(models):
    robot = MockRobot(build_world())
    robot.navigate_to("kitchen_table")                    # facing +x
    robot.look_toward((2.0, 0.1, 1.2))                     # behind the robot
    assert MockPoses(robot, models).camera().yaw == pytest.approx(1.24)


def test_person_spot_beside_a_place(models):
    from hrai_social.scene.poses import person_spot
    world = build_world()
    spot = person_spot(world, models, "armchair")
    assert math.dist(spot[:2], (-2.2, 2.1)) == pytest.approx(0.6) and spot[2] == 0.0
    world.people["luca"] = "armchair"
    assert MockPoses(MockRobot(world), models).positions()["luca"] == pytest.approx(spot)

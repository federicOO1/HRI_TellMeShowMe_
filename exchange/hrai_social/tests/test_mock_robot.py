import pytest

from hrai_social.models import GRIPPER, ActionType, GraspType, UnknownEntityError
from hrai_social.robot_api import MockRobot, PlanningError


def test_navigate_to_place_and_person(robot):
    assert robot.navigate_to("kitchen_table").success
    assert robot.world.robot_place == "kitchen_table"
    robot.navigate_to("nonna")
    assert robot.world.robot_place == "armchair"
    with pytest.raises(UnknownEntityError):
        robot.navigate_to("garage")


def test_pick_requires_reachability(robot):
    with pytest.raises(PlanningError):
        robot.plan_pick("blue_mug")
    robot.navigate_to("kitchen_table")
    plan = robot.plan_pick("blue_mug")
    assert plan.kind is ActionType.PICK
    assert plan.grasp is GraspType.SIDE
    assert "blue mug" in plan.description


def test_plan_does_not_change_world(robot):
    robot.navigate_to("kitchen_table")
    robot.plan_pick("bowl")
    assert robot.world.holding is None
    assert robot.world.obj("bowl").location == "kitchen_table"


def test_pick_with_explicit_and_invalid_grasp(robot):
    robot.navigate_to("kitchen_table")
    assert robot.plan_pick("blue_mug", GraspType.HANDLE).approach == "by the handle"
    with pytest.raises(PlanningError):
        robot.plan_pick("knife", GraspType.HANDLE)


def test_pick_execute_and_gripper_full(robot):
    robot.navigate_to("kitchen_table")
    assert robot.execute(robot.plan_pick("bowl")).success
    assert robot.world.holding == "bowl"
    assert robot.world.obj("bowl").location == GRIPPER
    with pytest.raises(PlanningError):
        robot.plan_pick("red_mug")


def test_place_on_tray_and_carry_tray(robot):
    robot.navigate_to("kitchen_counter")
    robot.execute(robot.plan_pick("tray"))
    robot.navigate_to("kitchen_table")
    robot.execute(robot.plan_place("tray", "kitchen_table"))
    robot.execute(robot.plan_pick("blue_mug"))
    robot.execute(robot.plan_place("blue_mug", "tray"))
    assert [o.name for o in robot.world.contents_of("tray")] == ["blue_mug"]
    robot.execute(robot.plan_pick("tray"))
    robot.navigate_to("nonna")
    assert robot.world.place_of("blue_mug") == "armchair"


def test_place_rejects_non_container_and_self(robot):
    robot.navigate_to("kitchen_table")
    robot.execute(robot.plan_pick("blue_mug"))
    with pytest.raises(PlanningError):
        robot.plan_place("blue_mug", "bowl")
    with pytest.raises(PlanningError):
        robot.plan_place("blue_mug", "blue_mug")
    with pytest.raises(PlanningError):
        robot.plan_place("red_mug", "kitchen_table")


def test_handover(robot):
    robot.navigate_to("kitchen_table")
    with pytest.raises(PlanningError):
        robot.handover("nonna")
    robot.execute(robot.plan_pick("blue_mug"))
    with pytest.raises(PlanningError):
        robot.handover("nonna")
    robot.navigate_to("nonna")
    assert robot.handover("nonna").success
    assert robot.world.holding is None
    assert robot.world.place_of("blue_mug") == "armchair"


def test_injected_failure_leaves_world_unchanged(robot):
    robot.navigate_to("kitchen_table")
    robot.inject_failure()
    result = robot.execute(robot.plan_pick("bowl"))
    assert not result.success
    assert robot.world.holding is None
    assert robot.execute(robot.plan_pick("bowl")).success


def test_random_failures_are_reproducible(world):
    def run():
        r = MockRobot(world.snapshot(), fail_rate=0.5, seed=42)
        r.navigate_to("kitchen_table")
        results = []
        for _ in range(10):
            picked = r.execute(r.plan_pick("bowl")).success
            results.append(picked)
            while picked and not r.execute(r.plan_place("bowl", "kitchen_table")).success:
                pass
        return results

    first, second = run(), run()
    assert first == second
    assert True in first and False in first


def test_say_and_look_at(robot):
    robot.say("Hello", to="nonna")
    robot.look_at("blue_mug")
    assert robot.spoken == [("nonna", "Hello")]
    assert robot.gaze == "blue_mug"
    with pytest.raises(UnknownEntityError):
        robot.look_at("ghost")


def test_notify_records_message(robot):
    result = robot.notify("nonna", "Luca asked for the knife")
    assert result.success
    assert robot.notifications == [("nonna", "Luca asked for the knife")]


def test_notify_unknown_person(robot):
    with pytest.raises(UnknownEntityError):
        robot.notify("stranger", "hi")

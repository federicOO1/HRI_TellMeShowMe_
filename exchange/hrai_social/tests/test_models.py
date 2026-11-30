import pytest

from hrai_social.models import GRIPPER, TrustLevel, UnknownEntityError, User


def test_trust_is_clamped():
    user = User("u", "U", age=30, trust=1.7)
    assert user.trust == 1.0
    user.adjust_trust(-5)
    assert user.trust == 0.0


@pytest.mark.parametrize(
    "trust, level",
    [(0.1, TrustLevel.LOW), (0.4, TrustLevel.MEDIUM), (0.7, TrustLevel.MEDIUM), (0.9, TrustLevel.HIGH)],
)
def test_trust_level_thresholds(trust, level):
    assert User("u", "U", age=30, trust=trust).trust_level is level


def test_scenario_users(users):
    assert users["nonna"].trust_level is TrustLevel.LOW
    assert users["luca"].trust_level is TrustLevel.HIGH
    assert users["luca"].is_child and not users["nonna"].is_child
    assert users["nonna"].preference("mug") == "blue_mug"


def test_place_of_follows_nested_locations(world):
    world.obj("blue_mug").location = "tray"
    world.obj("tray").location = GRIPPER
    world.robot_place = "armchair"
    assert world.place_of("blue_mug") == "armchair"
    assert world.room_of("blue_mug") == "living_room"


def test_place_of_person_and_unknown(world):
    world.obj("bowl").location = "nonna"
    assert world.place_of("bowl") == "armchair"
    with pytest.raises(UnknownEntityError):
        world.place_of("spoon")


def test_queries(world):
    assert {o.name for o in world.objects_in_category("mug")} == {"blue_mug", "red_mug"}
    assert "tray" not in {o.name for o in world.objects_at("kitchen_table")}
    assert world.people_at("armchair") == ["nonna"]


def test_snapshot_is_independent(world):
    snap = world.snapshot()
    world.obj("bowl").location = "armchair"
    assert snap.obj("bowl").location == "kitchen_table"


def test_places_have_approach_poses(world):
    assert all(p.pose is not None for p in world.places.values())
    assert world.places["dock"].pose == (0.0, 0.0, 0.0)

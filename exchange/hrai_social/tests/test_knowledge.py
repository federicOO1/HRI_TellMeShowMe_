from hrai_social.knowledge import is_risky, preferred_grasp, risk_reasons
from hrai_social.models import Action, ActionType, GraspType


def test_hot_object_prefers_handle(world):
    assert preferred_grasp(world.obj("teapot")) is GraspType.HANDLE


def test_default_grasp_for_neutral_object(world):
    assert preferred_grasp(world.obj("blue_mug")) is GraspType.SIDE


def test_user_preference_overrides_default(world, users):
    nonna = users["nonna"]
    nonna.preferences["grasp.mug"] = "handle"
    assert preferred_grasp(world.obj("blue_mug"), nonna) is GraspType.HANDLE
    assert preferred_grasp(world.obj("bowl"), nonna) is GraspType.SIDE


def test_learned_hot_mug_uses_handle(world):
    mug = world.obj("blue_mug")
    mug.properties.add("hot")
    assert preferred_grasp(mug) is GraspType.HANDLE


def test_infeasible_preference_falls_back(world, users):
    users["luca"].preferences["grasp.knife"] = "handle"
    assert preferred_grasp(world.obj("knife"), users["luca"]) is GraspType.TOP


def test_risk_reasons(world):
    pick_teapot = Action(ActionType.PICK, "nonna", obj="teapot")
    assert risk_reasons(pick_teapot, world) == ["the teapot is hot", "Luca is close by"]

    luca_takes_nonna_mug = Action(ActionType.PICK, "luca", obj="blue_mug")
    assert risk_reasons(luca_takes_nonna_mug, world) == ["the blue mug belongs to Nonna"]

    luca_takes_bowl = Action(ActionType.PICK, "luca", obj="bowl")
    assert not is_risky(luca_takes_bowl, world)


def test_non_manipulation_is_never_risky(world):
    assert not is_risky(Action(ActionType.NAVIGATE, "luca", target="armchair"), world)


def test_nonna_says_mug_is_hot(world):
    """Interaction 2: the robot cannot see that the mug is full; Nonna tells it."""
    mug = world.obj("blue_mug")
    assert preferred_grasp(mug) is GraspType.SIDE
    mug.state.add("filled")
    assert preferred_grasp(mug) is GraspType.HANDLE
    assert "the blue mug is hot" in risk_reasons(Action(ActionType.PICK, "nonna", obj="blue_mug"), world)


def test_personal_preference_applies_to_cold_mug(world, users):
    """What is learned is Nonna's preference, not the general rule hot -> handle."""
    nonna, luca = users["nonna"], users["luca"]
    nonna.preferences["grasp.mug"] = "handle"
    red_mug = world.obj("red_mug")
    assert preferred_grasp(red_mug, nonna) is GraspType.HANDLE
    assert preferred_grasp(red_mug, luca) is GraspType.SIDE


def test_medicine_and_fragile_are_risky(world):
    assert is_risky(Action(ActionType.PICK, "nonna", obj="pill_box"), world)
    world.obj("pill_box").properties.add("fragile")
    assert risk_reasons(Action(ActionType.PICK, "nonna", obj="pill_box"), world) == [
        "the pill box is fragile", "the pill box is medicine"]

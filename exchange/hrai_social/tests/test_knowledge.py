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
    assert risk_reasons(pick_teapot, world) == ["the teapot is hot", "luca is close by"]

    luca_takes_nonna_mug = Action(ActionType.PICK, "luca", obj="blue_mug")
    assert risk_reasons(luca_takes_nonna_mug, world) == ["the blue mug belongs to nonna"]

    luca_takes_bowl = Action(ActionType.PICK, "luca", obj="bowl")
    assert not is_risky(luca_takes_bowl, world)


def test_non_manipulation_is_never_risky(world):
    assert not is_risky(Action(ActionType.NAVIGATE, "luca", target="corridor"), world)

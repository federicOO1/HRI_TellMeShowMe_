import pytest
from datetime import time

from hrai_social.knowledge import Decision
from hrai_social.models import Action, ActionType


@pytest.mark.parametrize("action_type", [ActionType.PICK, ActionType.HANDOVER])
def test_luca_cannot_get_knife(rules, world, action_type):
    verdict = rules.check(Action(action_type, "luca", obj="knife", recipient="luca"), world)
    assert verdict.decision is Decision.DENY
    assert verdict.norms == ("child_safety",)
    assert "Luca is a child" in verdict.reasons[0]


def test_nonna_cannot_hand_knife_to_luca(rules, world):
    verdict = rules.check(Action(ActionType.HANDOVER, "nonna", obj="knife", recipient="luca"), world)
    assert verdict.decision is Decision.DENY


def test_nonna_can_get_knife(rules, world):
    assert rules.check(Action(ActionType.PICK, "nonna", obj="knife"), world).allowed


def test_luca_can_get_bowl(rules, world):
    assert rules.check(Action(ActionType.PICK, "luca", obj="bowl"), world).allowed


def test_personal_object_needs_confirmation(rules, world):
    verdict = rules.check(Action(ActionType.PICK, "luca", obj="blue_mug"), world)
    assert verdict.decision is Decision.CONFIRM
    assert verdict.reasons == ("the blue mug belongs to Nonna Rosa",)


def test_bringing_owner_her_object_is_allowed(rules, world):
    action = Action(ActionType.HANDOVER, "luca", obj="blue_mug", recipient="nonna")
    assert rules.check(action, world).allowed


def test_luca_cannot_modify_nonna_routine(rules, world):
    action = Action(ActionType.MODIFY_PROCEDURE, "luca", target="nonna_tea", owner="nonna")
    verdict = rules.check(action, world)
    assert verdict.decision is Decision.DENY
    assert verdict.norms == ("protected_routine",)


def test_luca_can_modify_own_routine(rules, world):
    action = Action(ActionType.MODIFY_PROCEDURE, "luca", target="luca_snack", owner="luca")
    assert rules.check(action, world).allowed


def test_deny_wins_over_confirm(rules, world):
    world.obj("knife").owner = "nonna"
    verdict = rules.check(Action(ActionType.PICK, "luca", obj="knife"), world)
    assert verdict.decision is Decision.DENY
    assert verdict.norms == ("child_safety",)


def test_unknown_user_is_denied(rules, world):
    verdict = rules.check(Action(ActionType.PICK, "stranger", obj="bowl"), world)
    assert verdict.decision is Decision.DENY


def test_social_actions_always_allowed(rules, world):
    assert rules.check(Action(ActionType.SAY, "luca", text="hi"), world).allowed


def test_child_safety_is_general_not_per_profile(users, world):
    """Any child, even one not in the family, is protected by the general norm."""
    from hrai_social.knowledge import RuleLayer
    from hrai_social.models import User

    guest = User("guest_kid", "Guest", age=8)
    rules = RuleLayer({**users, "guest_kid": guest})
    assert rules.check(Action(ActionType.PICK, "guest_kid", obj="knife"), world).decision is Decision.DENY
    assert rules.check(Action(ActionType.PICK, "guest_kid", obj="pill_box"), world).decision is Decision.DENY


def test_luca_cannot_get_medicine(rules, world):
    verdict = rules.check(Action(ActionType.PICK, "luca", obj="pill_box"), world)
    assert verdict.decision is Decision.DENY
    assert "child_safety" in verdict.norms


def test_nonna_dietary_restriction(rules, world):
    """Like the restaurant example: a restriction stored in the person's profile."""
    action = Action(ActionType.HANDOVER, "luca", obj="cookie_jar", recipient="nonna")
    verdict = rules.check(action, world)
    assert verdict.decision is Decision.DENY
    assert verdict.norms == ("forbidden_object",)
    assert rules.check(Action(ActionType.PICK, "luca", obj="cookie_jar"), world).allowed


def test_hot_teapot_is_inferred_not_stored(world):
    teapot = world.obj("teapot")
    assert "hot" not in teapot.properties
    from hrai_social.knowledge import properties_of
    assert "hot" in properties_of(teapot)
    teapot.state.discard("filled")
    assert "hot" not in properties_of(teapot)


@pytest.mark.parametrize("clock, decision", [(time(10, 0), Decision.CONFIRM), (time(16, 30), Decision.ALLOW)])
def test_tea_before_tea_time_needs_confirmation(rules, world, clock, decision):
    world.clock = clock
    verdict = rules.check(Action(ActionType.RUN_PROCEDURE, "nonna", target="nonna_tea"), world)
    assert verdict.decision is decision


def test_notify_is_always_allowed(rules, world):
    assert rules.check(Action(ActionType.NOTIFY, "luca", recipient="nonna"), world).allowed


# --- found by validation experiment 2 ------------------------------------------------------

def test_only_the_owner_changes_a_routine(world, users):
    from hrai_social.knowledge import RuleLayer
    from hrai_social.models import User
    everyone = {**users, "kid": User("kid", "Guest", age=8), "visitor": User("visitor", "Visitor", age=40)}
    rules = RuleLayer(everyone)
    for who in ("kid", "visitor", "luca"):
        action = Action(ActionType.MODIFY_PROCEDURE, who, target="nonna_tea", owner="nonna")
        assert rules.check(action, world).decision is Decision.DENY
    own = Action(ActionType.MODIFY_PROCEDURE, "nonna", target="nonna_tea", owner="nonna")
    assert rules.check(own, world).allowed

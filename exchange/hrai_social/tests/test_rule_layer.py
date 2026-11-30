import pytest

from hrai_social.knowledge import Decision
from hrai_social.models import Action, ActionType


@pytest.mark.parametrize("action_type", [ActionType.PICK, ActionType.HANDOVER])
def test_luca_cannot_get_knife(rules, world, action_type):
    verdict = rules.check(Action(action_type, "luca", obj="knife", recipient="luca"), world)
    assert verdict.decision is Decision.DENY
    assert verdict.norms == ("forbidden_object",)
    assert "Luca" in verdict.reasons[0]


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
    assert verdict.norms == ("forbidden_object",)


def test_unknown_user_is_denied(rules, world):
    verdict = rules.check(Action(ActionType.PICK, "stranger", obj="bowl"), world)
    assert verdict.decision is Decision.DENY


def test_social_actions_always_allowed(rules, world):
    assert rules.check(Action(ActionType.SAY, "luca", text="hi"), world).allowed

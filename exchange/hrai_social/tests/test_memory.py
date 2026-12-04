import json
from datetime import datetime

import pytest

from hrai_social.knowledge import Decision, RuleLayer
from hrai_social.memory import Memory, Procedure, Step, TrustEvent
from hrai_social.models import Action, ActionType, Interaction, Outcome, TrustLevel
from hrai_social.scenario import TEA_PROCEDURE, build_history, build_norms, build_users


@pytest.fixture
def memory():
    m = Memory.open(seed_users=build_users().values())
    yield m
    m.close()


def tea_procedure() -> Procedure:
    return Procedure(
        name=TEA_PROCEDURE, owner="nonna", author="luca",
        steps=[
            Step(ActionType.NAVIGATE, target="kitchen_counter"),
            Step(ActionType.PICK, obj="tray"),
            Step(ActionType.PLACE, obj="tray", target="kitchen_table"),
            Step(ActionType.PICK, obj="blue_mug"),
            Step(ActionType.PLACE, obj="blue_mug", target="tray"),
            Step(ActionType.PICK, obj="teapot"),
            Step(ActionType.PLACE, obj="teapot", target="tray"),
            Step(ActionType.PICK, obj="tray"),
            Step(ActionType.HANDOVER, obj="tray", recipient="nonna"),
        ],
        aliases=["the usual tea", "tea", "il solito tè", "tè"],
    )


# --- profiles ---------------------------------------------------------------

def test_seed_is_idempotent_and_does_not_overwrite(memory):
    memory.profiles.record("nonna", TrustEvent.APPROVAL)
    memory.profiles.seed(build_users().values())
    assert memory.profiles.get("nonna").trust == pytest.approx(0.33)


def test_profiles_persist_across_restarts(tmp_path):
    path = tmp_path / "memory.db"
    m = Memory.open(path, seed_users=build_users().values())
    m.profiles.learn_preference("nonna", "grasp.mug", "handle")
    m.profiles.record("nonna", TrustEvent.APPROVAL, note="handle grasp approved")
    m.close()

    m = Memory.open(path, seed_users=build_users().values())
    nonna = m.profiles.get("nonna")
    assert nonna.preferences["grasp.mug"] == "handle"
    assert nonna.trust == pytest.approx(0.33)
    assert [r.note for r in m.profiles.trust_history("nonna")] == ["handle grasp approved"]
    assert m.profiles.get("luca").forbidden_properties == set()
    m.close()


def test_interaction_2_correction_then_approval_raises_trust(memory):
    before = memory.profiles.get("nonna").trust
    memory.profiles.record("nonna", TrustEvent.CORRECTION, note="it's hot, by the handle")
    after = memory.profiles.record("nonna", TrustEvent.APPROVAL, note="handle grasp")
    assert after > before
    assert [r.event for r in memory.profiles.trust_history("nonna")] == [
        TrustEvent.CORRECTION, TrustEvent.APPROVAL]


def test_a_wrong_proposal_outweighs_an_approval(memory):
    """Calibration: trust rises only if the robot is wrong less than about 1 time in 5."""
    before = memory.profiles.get("nonna").trust
    memory.profiles.record("nonna", TrustEvent.REJECTION, note="wrong object")
    after = memory.profiles.record("nonna", TrustEvent.APPROVAL)
    assert after < before
    for _ in range(4):
        memory.profiles.record("nonna", TrustEvent.APPROVAL)
    assert memory.profiles.get("nonna").trust > before   # 4 right for 1 wrong: rises again


def test_explicit_statement_changes_gating_level(memory):
    nonna = memory.profiles.get("nonna")
    assert nonna.trust_level is TrustLevel.LOW
    memory.profiles.record("nonna", TrustEvent.MORE_AUTONOMY, note="you can just do it")
    assert nonna.trust_level is TrustLevel.MEDIUM
    memory.profiles.record("luca", TrustEvent.LESS_AUTONOMY, note="always ask me first")
    assert memory.profiles.get("luca").trust_level is TrustLevel.MEDIUM


def test_trust_is_clamped_and_logged_delta_is_real(memory):
    for _ in range(10):
        memory.profiles.record("luca", TrustEvent.MORE_AUTONOMY)
    history = memory.profiles.trust_history("luca")
    assert history[-1].trust_after == 1.0
    assert history[-1].delta == 0.0


def test_rule_layer_sees_live_profiles(memory, world):
    """The rule layer and the memory share the same User objects."""
    rules = RuleLayer(memory.profiles.users, build_norms())
    action = Action(ActionType.HANDOVER, "luca", obj="bowl", recipient="nonna")
    assert rules.check(action, world).allowed
    nonna = memory.profiles.get("nonna")
    nonna.forbidden_properties.add("sugary")
    world.obj("bowl").properties.add("sugary")
    assert rules.check(action, world).decision is Decision.DENY


def test_unknown_user(memory):
    with pytest.raises(KeyError):
        memory.profiles.record("stranger", TrustEvent.APPROVAL)


# --- episodic -------------------------------------------------------------------

def test_episode_roundtrip(memory):
    ep = Interaction("luca", "Give me the knife", datetime(2026, 11, 30, 10),
                     Action(ActionType.HANDOVER, "luca", obj="knife", recipient="luca"),
                     Outcome.REFUSED, "child_safety")
    memory.episodes.add(ep)
    [back] = memory.episodes.recent("luca")
    assert back == ep


def test_usual_object_from_history(memory, world):
    for ep in build_history():
        memory.episodes.add(ep)
    assert memory.episodes.usual_object("nonna", "mug", world) == "blue_mug"
    assert memory.episodes.usual_object("luca", "bowl", world) == "bowl"
    # Luca has no habit for mugs: the robot must ask (interaction 1, difficult case).
    assert memory.episodes.usual_object("luca", "mug", world) is None
    # Refused requests are not habits.
    assert memory.episodes.usual_object("luca", "knife", world) is None


def test_usual_object_needs_a_clear_habit(memory, world):
    def give(obj):
        return Interaction("nonna", "a mug", action=Action(ActionType.HANDOVER, "nonna", obj=obj),
                           outcome=Outcome.SUCCESS)
    for obj in ("blue_mug", "red_mug", "blue_mug", "red_mug"):
        memory.episodes.add(give(obj))
    assert memory.episodes.usual_object("nonna", "mug", world) is None  # tie


def test_counts(memory):
    for ep in build_history():
        memory.episodes.add(ep)
    assert memory.episodes.count() == len(build_history())
    assert memory.episodes.count("luca", Outcome.REFUSED) == 1


# --- procedural ---------------------------------------------------------------

def test_procedure_roundtrip_and_recall(memory):
    memory.procedures.save(tea_procedure())
    back = memory.procedures.get(TEA_PROCEDURE)
    assert back.steps == tea_procedure().steps
    assert back.author == "luca" and back.owner == "nonna"
    assert memory.procedures.match("Can I have the usual tea?").name == TEA_PROCEDURE
    assert memory.procedures.match("Vorrei il solito tè").name == TEA_PROCEDURE
    assert memory.procedures.match("Bring me the bowl") is None


def test_procedure_steps_become_actions(memory):
    memory.procedures.save(tea_procedure())
    actions = [s.as_action("nonna") for s in memory.procedures.get(TEA_PROCEDURE).steps]
    assert actions[-1] == Action(ActionType.HANDOVER, "nonna", obj="tray", recipient="nonna")


def test_longest_alias_wins(memory):
    memory.procedures.save(tea_procedure())
    memory.procedures.save(Procedure("luca_snack", "luca", "luca",
                                     [Step(ActionType.PICK, obj="bowl")], aliases=["snack"]))
    assert memory.procedures.match("snack time").name == "luca_snack"


def test_update_keeps_creation_time(memory):
    proc = tea_procedure()
    memory.procedures.save(proc)
    created = memory.procedures.get(TEA_PROCEDURE).created
    proc.steps.append(Step(ActionType.SAY, target="nonna"))
    memory.procedures.save(proc)
    back = memory.procedures.get(TEA_PROCEDURE)
    assert back.created == created and len(back.steps) == 10


def test_permissions(memory):
    proc = tea_procedure()
    assert proc.can_run("luca")
    proc.allowed_users = {"nonna"}
    assert not proc.can_run("luca") and proc.can_run("nonna")


# --- snapshot -----------------------------------------------------------------

def test_snapshot_is_json_and_shows_changes(memory):
    for ep in build_history():
        memory.episodes.add(ep)
    memory.procedures.save(tea_procedure())
    memory.profiles.learn_preference("nonna", "grasp.mug", "handle")
    memory.profiles.record("nonna", TrustEvent.APPROVAL, note="handle grasp")
    snap = memory.snapshot("nonna")
    json.dumps(snap)
    assert snap["preferences"]["grasp.mug"] == "handle"
    assert snap["trust_history"][0]["note"] == "handle grasp"
    assert snap["recent_episodes"][0]["object"] == "blue_mug"
    assert snap["procedures_owned"] == [TEA_PROCEDURE]
    assert memory.snapshot("stranger") == {"user_id": "stranger", "known": False}

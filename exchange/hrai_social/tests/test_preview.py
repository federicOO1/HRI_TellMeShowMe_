import pytest

from hrai_social.knowledge import RuleLayer, properties_of
from hrai_social.memory import Memory, TrustEvent
from hrai_social.models import Action, ActionType, GraspType, Outcome, TrustLevel, User
from hrai_social.perception import SpeakerEstimate, conservative_profile
from hrai_social.preview import GateMode, GatingPolicy, Phase, PreviewManager, decide
from hrai_social.robot_api import MockRobot
from hrai_social.scenario import build_norms, build_users, build_world


@pytest.fixture
def memory():
    m = Memory.open(seed_users=build_users().values())
    yield m
    m.close()


@pytest.fixture
def robot():
    return MockRobot(build_world(), seed=0)


@pytest.fixture
def manager(robot, memory):
    return PreviewManager(robot, memory, RuleLayer(memory.profiles.users, build_norms()))


def pick(who, obj):
    return Action(ActionType.PICK, who, obj=obj)


# --- gating ---------------------------------------------------------------------------

@pytest.mark.parametrize("trust, obj, luca_at, mode", [
    (0.2, "red_mug", "armchair", GateMode.ASK),           # low: always ask
    (0.5, "red_mug", "armchair", GateMode.NARRATE),       # medium, nothing risky
    (0.5, "bowl", "kitchen_table", GateMode.ASK),         # medium, bystander
    (0.5, "teapot", "armchair", GateMode.ASK),            # medium, hot
    (0.9, "teapot", "kitchen_table", GateMode.NARRATE),   # high: narrate even if risky
])
def test_adaptive_gating(world, users, trust, obj, luca_at, mode):
    users["nonna"].trust = trust
    world.people["luca"] = luca_at
    assert decide(pick("nonna", obj), users["nonna"], world).mode is mode


def test_norm_confirmation_overrides_high_trust(world, users, rules):
    action = pick("luca", "blue_mug")
    verdict = rules.check(action, world)
    gate = decide(action, users["luca"], world, verdict)
    assert gate.mode is GateMode.ASK
    assert gate.reasons == ("the blue mug belongs to Nonna Rosa",)


@pytest.mark.parametrize("policy, mode", [(GatingPolicy.ALWAYS, GateMode.ASK),
                                          (GatingPolicy.NEVER, GateMode.NARRATE)])
def test_baseline_policies(world, users, policy, mode):
    assert decide(pick("luca", "bowl"), users["luca"], world, policy=policy).mode is mode


def test_navigation_is_never_previewed(world, users):
    nav = Action(ActionType.NAVIGATE, "nonna", target="kitchen_table")
    assert decide(nav, users["nonna"], world).mode is GateMode.NARRATE


# --- interaction 2: reject with a constraint, re-plan, approve ---------------------------

def test_interaction_2(manager, robot, memory):
    nonna = memory.profiles.get("nonna")
    turn = manager.request(pick("nonna", "blue_mug"), "Bring me my mug")
    assert turn.phase is Phase.WAIT_CONSENT
    assert turn.plan.grasp is GraspType.SIDE
    assert robot.previews[-1].grasp is GraspType.SIDE
    assert robot.world.holding is None                      # nothing moves before consent
    assert "Shall I go ahead?" in turn.said[-1]

    turn = manager.respond("No, it's hot, take it by the handle", "nonna")
    assert turn.phase is Phase.WAIT_CONSENT
    assert turn.plan.grasp is GraspType.HANDLE
    assert "hot" in properties_of(robot.world.obj("blue_mug"))
    assert nonna.preferences["grasp.mug"] == "handle"
    assert robot.world.holding is None

    turn = manager.respond("Yes, go ahead", "nonna")
    assert turn.phase is Phase.DONE
    assert robot.world.holding == "blue_mug"
    assert nonna.trust == pytest.approx(0.31)                # 0.30 - 0.02 (correction) + 0.03
    events = [r.event for r in memory.profiles.trust_history("nonna")]
    assert events == [TrustEvent.CORRECTION, TrustEvent.APPROVAL]
    [episode] = memory.episodes.recent("nonna", 1)
    assert episode.outcome is Outcome.SUCCESS and "handle" in episode.feedback


def test_learned_preference_used_next_time(manager, robot, memory):
    memory.profiles.learn_preference("nonna", "grasp.mug", "handle")
    turn = manager.request(pick("nonna", "red_mug"))
    assert turn.plan.grasp is GraspType.HANDLE
    assert "by the handle, as you like." in turn.said[-1]


def test_fact_alone_triggers_replan(manager, robot):
    """'Careful, it's hot!' without saying how: the knowledge chooses the handle."""
    manager.request(pick("nonna", "blue_mug"))
    turn = manager.respond("Careful, it's hot!", "nonna")
    assert turn.phase is Phase.WAIT_CONSENT and turn.plan.grasp is GraspType.HANDLE


def test_plain_rejection_cancels(manager, robot, memory):
    manager.request(pick("nonna", "bowl"))
    turn = manager.respond("No", "nonna")
    assert turn.phase is Phase.CANCELLED
    assert manager.pending is None and robot.world.holding is None
    assert memory.episodes.recent("nonna", 1)[0].outcome is Outcome.CANCELLED


def test_unclear_reply_asks_again(manager):
    manager.request(pick("nonna", "bowl"))
    turn = manager.respond("hmm, the weather is nice", "nonna")
    assert turn.phase is Phase.WAIT_CONSENT and "yes, no" in turn.said[-1]


def test_only_the_requester_can_approve_but_anyone_can_stop(manager, robot, memory):
    manager.request(pick("nonna", "bowl"))
    turn = manager.respond("yes", "luca")
    assert turn.phase is Phase.WAIT_CONSENT and "Nonna Rosa's answer" in turn.said[-1]
    turn = manager.respond("Stop!", "luca")
    assert turn.phase is Phase.CANCELLED
    assert memory.profiles.trust_history("nonna")[-1].event is TrustEvent.INTERRUPTION


def test_impossible_constraint_asks_for_help(manager):
    manager.request(pick("nonna", "bowl"))           # a bowl has no handle
    turn = manager.respond("No, by the handle", "nonna")
    assert turn.phase is Phase.ASK_HELP


def test_too_many_replans_asks_for_help(manager):
    manager.max_replans = 1
    manager.request(pick("nonna", "blue_mug"))
    manager.respond("No, by the handle", "nonna")
    turn = manager.respond("No, from above", "nonna")
    assert turn.phase is Phase.ASK_HELP


# --- interaction 3 and norms ---------------------------------------------------------------

def test_interaction_3_trusting_user_no_preview(manager, robot):
    turn = manager.request(pick("luca", "bowl"), "Give me the bowl")
    assert turn.phase is Phase.DONE
    assert robot.previews == []
    assert turn.said[-1] == "Picking up the bowl."          # low verbosity
    assert robot.world.holding == "bowl"


def test_refusal_speaks_to_the_child(manager, robot, memory):
    turn = manager.request(pick("luca", "knife"), "Give me the knife")
    assert turn.phase is Phase.REFUSED
    assert "you are a child" in turn.said[-1]
    assert robot.world.robot_place == "dock"                # it did not even move
    assert memory.episodes.recent("luca", 1)[0].outcome is Outcome.REFUSED


def test_uncertain_speaker_is_refused_and_not_learned_from(manager, memory, robot):
    est = SpeakerEstimate(None, 0.5, ("nonna", "luca"))
    profile = conservative_profile(est, memory.profiles.users)
    turn = manager.request(Action(ActionType.PICK, profile.user_id, obj="knife"), requester=profile)
    assert turn.phase is Phase.REFUSED and "not sure who is speaking" in turn.said[-1]
    turn = manager.request(Action(ActionType.PICK, profile.user_id, obj="blue_mug"), requester=profile)
    assert turn.phase is Phase.WAIT_CONSENT
    manager.respond("yes", "nonna")
    assert memory.profiles.trust_history("nonna") == []       # nobody's trust changes


def test_unknown_person_refused(manager):
    turn = manager.request(pick("visitor", "bowl"))
    assert turn.phase is Phase.REFUSED and "don't know you" in turn.said[-1]


def test_execution_failure_is_reported(manager, robot, memory):
    robot.inject_failure()
    turn = manager.request(pick("luca", "bowl"))
    assert turn.phase is Phase.FAILED and "couldn't" in turn.said[-1]
    assert memory.episodes.recent("luca", 1)[0].outcome is Outcome.FAILURE


def test_place_goes_to_the_container(manager, robot):
    manager.request(pick("luca", "red_mug"))
    turn = manager.request(Action(ActionType.PLACE, "luca", obj="red_mug", target="tray"))
    assert turn.phase is Phase.DONE
    assert robot.world.robot_place == "kitchen_counter"
    assert robot.world.obj("red_mug").location == "tray"


def test_second_request_while_waiting_is_an_error(manager):
    manager.request(pick("nonna", "bowl"))
    with pytest.raises(RuntimeError):
        manager.request(pick("nonna", "red_mug"))


def test_trust_rises_into_medium_and_changes_behaviour(manager, memory, robot):
    """After enough approvals Nonna reaches medium trust: harmless actions are only narrated."""
    nonna = memory.profiles.get("nonna")
    robot.world.people["luca"] = "armchair"
    for _ in range(4):                                         # 0.30 + 4 x 0.03 = 0.42
        manager.request(pick("nonna", "red_mug"))
        manager.respond("yes", "nonna")
        robot.world.obj("red_mug").location = "kitchen_table"
        robot.world.holding = None
    assert nonna.trust_level is TrustLevel.MEDIUM
    shown = len(robot.previews)
    turn = manager.request(pick("nonna", "red_mug"))
    assert turn.phase is Phase.DONE and len(robot.previews) == shown


def test_plain_no_is_a_rejection_a_constraint_is_a_correction(manager, memory):
    manager.request(pick("nonna", "bowl"))
    manager.respond("No", "nonna")
    manager.request(pick("nonna", "blue_mug"))
    manager.respond("No, by the handle", "nonna")
    events = [r.event for r in memory.profiles.trust_history("nonna")]
    assert events == [TrustEvent.REJECTION, TrustEvent.CORRECTION]

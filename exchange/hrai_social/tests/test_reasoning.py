import pytest

from hrai_social.knowledge import RuleLayer
from hrai_social.memory import Memory, Procedure, Step, TrustEvent
from hrai_social.models import ActionType, GraspType, Outcome
from hrai_social.perception import SpeakerEstimate
from hrai_social.reasoning import DialogueManager, IntentKind, State, object_ref, parse
from hrai_social.reasoning.intents import is_bare
from hrai_social.robot_api import MockRobot
from hrai_social.scenario import TEA_PROCEDURE, build_history, build_norms, build_users, build_world
from datetime import time

NAMES = {"nonna": "Nonna Rosa", "luca": "Luca"}


@pytest.fixture
def memory():
    m = Memory.open(seed_users=build_users().values())
    for ep in build_history():
        m.episodes.add(ep)
    yield m
    m.close()


@pytest.fixture
def robot():
    return MockRobot(build_world(), seed=0)


@pytest.fixture
def dm(robot, memory):
    return DialogueManager(robot, memory, RuleLayer(memory.profiles.users, build_norms()))


def tea():
    return Procedure(TEA_PROCEDURE, owner="nonna", author="luca", aliases=["the usual tea"],
                     steps=[Step(ActionType.PICK, obj="tray"),
                            Step(ActionType.PLACE, obj="tray", target="kitchen_table"),
                            Step(ActionType.PICK, obj="blue_mug"),
                            Step(ActionType.PLACE, obj="blue_mug", target="tray"),
                            Step(ActionType.PICK, obj="teapot"),
                            Step(ActionType.PLACE, obj="teapot", target="tray"),
                            Step(ActionType.PICK, obj="tray"),
                            Step(ActionType.HANDOVER, obj="tray", recipient="nonna")])


# --- intents --------------------------------------------------------------------------

@pytest.mark.parametrize("text, kind", [
    ("Bring me my mug", IntentKind.BRING),
    ("Could you get me my cup", IntentKind.BRING),
    ("Hand me the knife", IntentKind.BRING),
    ("Stop!", IntentKind.STOP),
    ("You can just do it", IntentKind.MORE_AUTONOMY),
    ("No need to ask, just do it", IntentKind.MORE_AUTONOMY),
    ("Always ask me first", IntentKind.LESS_AUTONOMY),
    ("Please always ask", IntentKind.LESS_AUTONOMY),
    ("Let me teach you something", IntentKind.TEACH),
    ("It's me, Nonna", IntentKind.IDENTIFY),
    ("I am Luca", IntentKind.IDENTIFY),
    ("yes", IntentKind.YES),
    ("no", IntentKind.NO),
    ("what a nice day", IntentKind.UNKNOWN),
])
def test_intent_kinds(text, kind):
    assert parse(text, NAMES).kind is kind


def test_bring_recipient():
    assert parse("Bring the cookies to Nonna", NAMES).recipient == "nonna"
    assert parse("Take the cookies to Luca", NAMES).recipient == "luca"
    assert parse("Bring me a mug", NAMES).recipient is None


def test_procedure_has_priority():
    assert parse("Bring me the usual tea", NAMES, procedure=TEA_PROCEDURE).kind is IntentKind.RUN_PROCEDURE


@pytest.mark.parametrize("text, category, color, possessive, deictic", [
    ("my mug", "mug", None, True, False),
    ("that cup", "mug", None, False, True),
    ("the red one", None, "red", False, False),
    ("the blue cup", "mug", "blue", False, False),
    ("the cookies", "jar", None, False, False),
])
def test_object_ref(text, category, color, possessive, deictic):
    ref = object_ref(text)
    assert (ref.category, ref.color, ref.possessive, ref.deictic) == (category, color, possessive, deictic)


@pytest.mark.parametrize("text, category", [
    ("the teacup", "mug"), ("the kettle", "teapot"), ("some biscuits", "jar"), ("my tablets", "medicine"),
])
def test_object_synonyms(text, category):
    ref = object_ref(text)
    assert ref.category == category and ref.corrected is None


@pytest.mark.parametrize("text, category, corrected", [
    ("Bring me my jug", "mug", "jug -> mug"),
    ("bring me the knif", "knife", "knif -> knife"),
    ("give me the bwol", "bowl", "bwol -> bowl"),
    ("the cookis please", "jar", "cookis -> cookie"),
])
def test_misspelt_object_is_guessed(text, category, corrected):
    ref = object_ref(text)
    assert (ref.category, ref.corrected) == (category, corrected)


@pytest.mark.parametrize("text", [
    "Bring me the tea", "give it to my mum", "what a nice day", "the red one", "bring me the bed",
])
def test_no_guess_without_a_near_object_word(text):
    ref = object_ref(text)
    assert ref is None or ref.corrected is None


@pytest.mark.parametrize("text, bare", [
    ("my mug", True), ("the tea cup", True), ("the tray", True), ("the red one, please", True),
    ("where is my mug?", False), ("is that my mug", False), ("no, not the mug", False),
    ("I really would like to have my mug now", False), ("what a nice day", False),
])
def test_is_bare(text, bare):
    assert is_bare(text) is bare


# --- interaction 1 ------------------------------------------------------------------------

def test_my_mug_resolved_from_ownership(dm, robot):
    reply = dm.hear("Bring me my mug", "nonna")
    assert "Your blue mug." in reply.said
    assert reply.state is State.WAIT_CONSENT            # Nonna: low trust
    assert robot.previews[-1].obj == "blue_mug"


def test_that_cup_needs_a_question(dm, robot):
    reply = dm.hear("Bring me that cup", "luca")
    assert reply.state is State.CLARIFY
    assert reply.said == ["Which one: the blue mug or the red mug?"]
    reply = dm.hear("the red one", "luca")
    assert reply.state is State.IDLE
    assert robot.world.obj("red_mug").location == "luca"


def test_pointing_resolves_without_question(dm, robot):
    reply = dm.hear("Bring me that cup", "luca", pointing="red_mug")
    assert robot.world.obj("red_mug").location == "luca"
    assert any("pointing" in e for e in reply.events)


def test_pointing_answers_the_question(dm, robot):
    dm.hear("Bring me that cup", "luca")
    dm.hear("this one", "luca", pointing="blue_mug")
    # Nonna's mug: the personal-object norm asks for a confirmation even with high trust
    assert dm.preview.pending is not None


def test_unclear_answer_twice_gives_up(dm):
    dm.hear("Bring me that cup", "luca")
    assert dm.hear("hmm", "luca").state is State.CLARIFY
    reply = dm.hear("I don't know", "luca")
    assert reply.state is State.IDLE and "show me" in reply.said[-1]


def test_habit_resolves_category(dm, memory, robot):
    memory.profiles.get("nonna").preferences.pop("mug")
    reply = dm.hear("Bring me a mug", "nonna")
    assert "The blue mug, as usual." in reply.said


def test_new_request_replaces_open_question(dm, robot):
    dm.hear("Bring me that cup", "luca")
    dm.hear("Give me the bowl", "luca")
    assert robot.world.obj("bowl").location == "luca"


def test_only_the_asked_person_answers(dm, robot):
    dm.hear("Bring me that cup", "luca")
    dm.hear("the red one", "nonna")
    assert dm.question is not None


def test_the_object_alone_is_a_request(dm, robot):
    reply = dm.hear("my mug", "nonna")
    assert "Your blue mug." in reply.said and robot.previews[-1].obj == "blue_mug"


def test_the_object_alone_after_what_should_i_bring(dm, robot):
    assert dm.hear("Bring me the tea", "nonna").said == ["What should I bring?"]
    dm.hear("the tea cup", "nonna")
    assert robot.previews[-1].obj == "blue_mug"


def test_a_guessed_word_is_always_previewed(dm, robot):
    # Luca has high trust: the bowl comes without a preview, unless "bowl" was only a guess.
    reply = dm.hear("give me the bwol", "luca")
    assert reply.state is State.WAIT_CONSENT and robot.previews[-1].obj == "bowl"
    assert any("read bwol -> bowl" in e for e in reply.events)


def test_a_guessed_word_still_meets_the_rules(dm, robot):
    reply = dm.hear("bring me the knif", "luca")
    assert "children may not have sharp objects" in reply.said[0] and robot.previews == []


def test_a_question_about_an_object_is_not_a_request(dm, robot):
    reply = dm.hear("where is my mug?", "nonna")
    assert robot.previews == [] and "didn't understand" in reply.said[-1]


def test_missing_object(dm):
    reply = dm.hear("Bring me the tray, the blue one", "luca")
    assert "can't see any" in reply.said[-1]


# --- interaction 2 and 3 through the dialogue -------------------------------------------------

def test_full_bring_with_correction(dm, robot, memory):
    dm.hear("Bring me my mug", "nonna")
    reply = dm.hear("No, it's hot, take it by the handle", "nonna")
    assert reply.state is State.WAIT_CONSENT
    reply = dm.hear("Yes", "nonna")
    assert reply.said[-1] == "Here you are."
    assert robot.world.obj("blue_mug").location == "nonna"
    assert robot.previews[-1].grasp is GraspType.HANDLE
    handover = memory.episodes.recent("nonna", 1)[0]
    assert handover.action.type is ActionType.HANDOVER and handover.outcome is Outcome.SUCCESS


def test_trusting_user_gets_it_directly(dm, robot):
    reply = dm.hear("Give me the bowl", "luca")
    assert reply.state is State.IDLE and robot.previews == []
    assert robot.world.obj("bowl").location == "luca"


def test_stop_during_preview(dm, robot):
    dm.hear("Bring me my mug", "nonna")
    reply = dm.hear("Stop", "luca")
    assert reply.state is State.IDLE and robot.world.holding is None


def test_failed_handover_is_reported(dm, robot):
    robot.world.people["luca"] = "kitchen_table"
    dm.hear("Give me the bowl", "luca")
    robot.world.obj("bowl").location = "kitchen_table"
    robot.inject_failure()
    robot.world.holding = None
    reply = dm.hear("Give me the bowl", "luca")
    assert "couldn't" in reply.said[-1]


# --- interaction 5 ----------------------------------------------------------------------------

def test_knife_refused_and_nonna_called(dm, robot, memory):
    reply = dm.hear("Give me the knife", "luca")
    assert "you are a child" in reply.said[0]
    assert reply.said[1] == "Shall I ask Nonna?" and reply.state is State.YES_NO
    assert robot.world.robot_place == "dock"
    reply = dm.hear("yes", "luca")
    assert robot.notifications == [("nonna", "Luca asked for the knife.")]
    assert memory.episodes.recent("luca", 1)[0].outcome is Outcome.REFUSED


def test_cookies_for_nonna_refused_without_call(dm):
    reply = dm.hear("Bring the cookies to Nonna", "luca")
    assert "sugary" in reply.said[0] and reply.state is State.IDLE


def test_uncertain_speaker_asked_then_identified(dm, robot):
    est = SpeakerEstimate(None, 0.6, ("nonna", "luca"))
    reply = dm.hear("Give me the knife", est)
    assert "not sure who is speaking" in reply.said[0]
    reply = dm.hear("Bring me the bowl", est)
    assert reply.said == ["I'm not sure who is speaking. Who is asking?"]
    reply = dm.hear("It's me, Luca", est)
    assert robot.world.obj("bowl").location == "luca"


def test_identity_claim_must_be_plausible(dm, robot):
    est = SpeakerEstimate(None, 0.4, ("luca",))
    dm.hear("Bring me the knife", est)
    reply = dm.hear("It's me, Nonna", est)
    assert "doesn't match" in reply.said[0]
    assert robot.world.holding is None


def test_unknown_person(dm):
    reply = dm.hear("Bring me the bowl", SpeakerEstimate(None, 0.1, ()))
    assert "don't know you" in reply.said[0]


# --- autonomy and routines ----------------------------------------------------------------------

def test_autonomy_statements_change_trust(dm, memory):
    dm.hear("You can just do it", "nonna")
    assert memory.profiles.get("nonna").trust_level.value == "medium"
    dm.hear("Always ask me first", "luca")
    assert memory.profiles.trust_history("luca")[-1].event is TrustEvent.LESS_AUTONOMY


def test_routine_before_tea_time_needs_confirmation(dm, memory, robot):
    memory.procedures.save(tea())
    robot.world.clock = time(11, 0)
    reply = dm.hear("The usual tea, please", "nonna")
    assert reply.state is State.YES_NO and "16:00" in reply.said[0]
    reply = dm.hear("Yes", "nonna")
    assert robot.world.obj("tray").location == "nonna"
    assert robot.world.obj("teapot").location == "tray"
    assert robot.previews == []                          # approved once, as a whole


def test_routine_at_tea_time_asks_once_for_low_trust(dm, memory, robot):
    memory.procedures.save(tea())
    robot.world.clock = time(16, 30)
    reply = dm.hear("The usual tea", "nonna")
    assert reply.state is State.YES_NO and "as Luca taught me" in reply.said[0]
    dm.hear("no", "nonna")
    assert robot.world.obj("tray").location == "kitchen_counter"


def test_routine_runs_directly_for_high_trust(dm, memory, robot):
    memory.procedures.save(tea())
    robot.world.clock = time(17, 0)
    memory.profiles.get("nonna").trust = 0.9
    dm.hear("the usual tea", "nonna")
    assert robot.world.obj("tray").location == "nonna"


# --- found by validation experiment 1 ------------------------------------------------------

def test_gesture_without_object_words(dm, robot):
    dm.hear("Give me that", "luca", pointing="bowl")
    assert robot.world.obj("bowl").location == "luca"


def test_polite_request_without_verb(dm, robot):
    reply = dm.hear("My cup, please", "nonna")
    assert "Your blue mug." in reply.said

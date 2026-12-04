from datetime import time

import pytest

from hrai_social.coaching import InstrKind, parse_instruction, routine_name, summary
from hrai_social.knowledge import RuleLayer
from hrai_social.memory import Memory, Procedure, Step
from hrai_social.models import ActionResult, ActionType, Outcome
from hrai_social.reasoning import DialogueManager, State
from hrai_social.robot_api import MockRobot
from hrai_social.scenario import TEA_PROCEDURE, build_norms, build_users, build_world

NAMES = {"nonna": "Nonna Rosa", "luca": "Luca"}

LESSON_EN = ["Let me teach you Nonna's tea", "Put the tray on the table", "Put the mug on the tray",
             "Now the teapot", "Bring the tray to Nonna", "That's it"]
LESSON_EN2 = ["I'll teach you how to make Nonna's tea", "Place the tray on the table",
              "Set the mug on the tray", "Then the teapot", "Take the tray to Nonna", "I'm done"]


@pytest.fixture
def memory():
    m = Memory.open(seed_users=build_users().values())
    yield m
    m.close()


@pytest.fixture
def rules(memory):
    return RuleLayer(memory.profiles.users, build_norms())


@pytest.fixture
def robot():
    return MockRobot(build_world(), seed=0)


@pytest.fixture
def dm(robot, memory, rules):
    return DialogueManager(robot, memory, rules)


def teach(dm, lines, who="luca"):
    return [dm.hear(line, who) for line in lines]


# --- parsing --------------------------------------------------------------------------

@pytest.mark.parametrize("text, kind", [
    ("Put the mug on the tray", InstrKind.PUT),
    ("Place the mug onto the tray", InstrKind.PUT),
    ("Now the teapot", InstrKind.AGAIN),
    ("Then the teapot", InstrKind.AGAIN),
    ("Bring the tray to Nonna", InstrKind.BRING),
    ("Take the tray to Nonna", InstrKind.BRING),
    ("Pick up the bowl", InstrKind.PICK),
    ("Go to the counter", InstrKind.GO),
    ("Go to the table", InstrKind.GO),
    ("That's it", InstrKind.FINISH),
    ("I'm done!", InstrKind.FINISH),
    ("Never mind", InstrKind.ABORT),
    ("sing a song", InstrKind.UNKNOWN),
])
def test_instruction_kinds(text, kind):
    assert parse_instruction(text, NAMES).kind is kind


def test_put_targets():
    put = parse_instruction("Put the tray on the table", NAMES)
    assert put.obj.category == "tray" and put.target_place == "kitchen_table"
    put = parse_instruction("Set the mug on the tray", NAMES)
    assert put.obj.category == "mug" and put.target_obj.category == "tray"


@pytest.mark.parametrize("utterance", ["Let me teach you Nonna's tea",
                                       "I'll teach you how to make Nonna's tea"])
def test_routine_name_same_for_both_phrasings(utterance, memory):
    name, owner, aliases = routine_name(utterance, memory.profiles.get("luca"), memory.profiles.users)
    assert (name, owner) == (TEA_PROCEDURE, "nonna")
    assert "the usual tea" in aliases


def test_own_routine(memory):
    name, owner, _ = routine_name("Let me teach you my snack", memory.profiles.get("luca"),
                                  memory.profiles.users)
    assert (name, owner) == ("luca_snack", "luca")


# --- a full lesson ----------------------------------------------------------------------

@pytest.mark.parametrize("lesson", [LESSON_EN, LESSON_EN2])
def test_luca_teaches_nonna_tea(lesson, dm, robot, memory):
    replies = teach(dm, lesson)
    assert all(r.state is State.IDLE for r in replies)
    proc = memory.procedures.get(TEA_PROCEDURE)
    assert proc.author == "luca" and proc.owner == "nonna"
    assert [s.type for s in proc.steps] == [ActionType.PICK, ActionType.PLACE] * 3 + [
        ActionType.PICK, ActionType.HANDOVER]
    # "the mug" in Nonna's routine is Nonna's mug
    assert any(s.obj == "blue_mug" for s in proc.steps)
    assert robot.world.obj("tray").location == "nonna"
    assert "I've learned" in replies[-1].said[-1]
    assert memory.episodes.recent("luca", 1)[0].action.type is ActionType.MODIFY_PROCEDURE


def test_summary_is_readable(dm, memory):
    teach(dm, LESSON_EN)
    text = summary(memory.procedures.get(TEA_PROCEDURE).steps, memory.profiles.users)
    assert text == ("put the tray on the kitchen table; put the blue mug on the tray; "
                    "put the teapot on the tray; bring the tray to Nonna Rosa")


def test_nonna_recalls_what_luca_taught(dm, memory, rules):
    teach(dm, LESSON_EN)
    world = build_world()
    world.clock = time(16, 30)
    robot = MockRobot(world, seed=0)
    dm2 = DialogueManager(robot, memory, rules)
    reply = dm2.hear("Could I have the usual tea?", "nonna")
    assert reply.state is State.YES_NO and "as Luca taught me" in reply.said[0]
    dm2.hear("yes", "nonna")
    assert robot.world.obj("tray").location == "nonna"
    assert {o.name for o in robot.world.contents_of("tray")} == {"blue_mug", "teapot"}


def test_failed_step_is_not_recorded(dm, robot, memory):
    dm.hear("Let me teach you Nonna's tea", "luca")
    robot.inject_failure()
    reply = dm.hear("Put the tray on the table", "luca")
    assert "didn't record" in reply.said[-1]
    reply = dm.hear("Put the tray on the table", "luca")
    assert dm.coaching.steps and reply.said[-1].startswith("Got it")


def test_a_step_with_the_object_still_in_hand_records_its_pick(dm, robot, memory, rules):
    """As in Gazebo: no room on the table, so the tray stays in hand and goes to Nonna."""
    execute = robot.execute

    def no_room(plan):
        if plan.kind is ActionType.PLACE:
            return ActionResult(False, "no free spot on the table")
        return execute(plan)

    robot.execute = no_room
    dm.hear("Let me teach you Nonna's tea", "luca")
    assert "didn't record" in dm.hear("Put the tray on the table", "luca").said[-1]
    assert robot.world.holding == "tray" and dm.coaching.steps == []
    robot.execute = execute
    reply = dm.hear("Bring the tray to Nonna", "luca")
    assert "recorded the pick of the tray, already in hand" in reply.events
    dm.hear("That's it", "luca")
    proc = memory.procedures.get(TEA_PROCEDURE)
    assert [(s.type, s.obj) for s in proc.steps] == [(ActionType.PICK, "tray"),
                                                      (ActionType.HANDOVER, "tray")]
    world = build_world()
    world.clock = time(16, 30)
    robot = MockRobot(world, seed=0)
    dm2 = DialogueManager(robot, memory, rules)
    dm2.hear("The usual tea, please", "nonna")
    dm2.hear("yes", "nonna")
    assert robot.world.obj("tray").location == "nonna"


def test_rejected_step_is_not_recorded(dm, memory):
    memory.profiles.get("luca").trust = 0.2           # low trust: every step is previewed
    dm.hear("Let me teach you my snack", "luca")
    dm.hear("Pick up the bowl", "luca")
    reply = dm.hear("no", "luca")
    assert "didn't record" in reply.said[-1] and dm.coaching.steps == []


def test_unsafe_step_is_refused_and_not_recorded(dm):
    dm.hear("Let me teach you Nonna's tea", "luca")
    reply = dm.hear("Put the knife on the tray", "luca")
    assert "you are a child" in reply.said[0]
    assert dm.coaching.steps == []


def test_luca_cannot_change_nonna_routine(dm, memory):
    memory.procedures.save(Procedure(TEA_PROCEDURE, "nonna", "nonna", [Step(ActionType.PICK, obj="tray")]))
    reply = dm.hear("Let me teach you Nonna's tea", "luca")
    assert "you may not change Nonna Rosa's routines" in reply.said[0]
    assert dm.coaching is None
    assert len(memory.procedures.get(TEA_PROCEDURE).steps) == 1


def test_nonna_can_replace_her_routine(dm, memory):
    memory.procedures.save(Procedure(TEA_PROCEDURE, "nonna", "luca", [Step(ActionType.PICK, obj="tray")]))
    reply = dm.hear("I'll teach you how to make Nonna's tea", "nonna")
    assert "I'll replace it" in reply.said[0]


def test_abort_and_empty_finish(dm, memory):
    dm.hear("Let me teach you my snack", "luca")
    assert "any step" in dm.hear("done", "luca").said[0]
    dm.hear("forget it", "luca")
    assert dm.coaching is None and memory.procedures.all() == []


def test_ambiguous_object_asks_for_details(dm):
    dm.hear("Let me teach you my snack", "luca")   # Luca has no mug preference
    reply = dm.hear("Pick up the mug", "luca")
    assert reply.said[0].startswith("Which one: the blue mug or the red mug?") and dm.coaching.steps == []


def test_others_are_served_normally_during_a_lesson(dm, robot):
    dm.hear("Let me teach you my snack", "luca")
    dm.hear("Bring me my mug", "nonna")
    assert dm.preview.pending is not None              # Nonna's own request, previewed
    assert dm.coaching is not None                     # the lesson is still open


def test_stop_during_lesson_keeps_recorded_steps(dm):
    dm.hear("Let me teach you Nonna's tea", "luca")
    dm.hear("Put the tray on the table", "luca")
    dm.hear("Stop", "nonna")
    assert len(dm.coaching.steps) == 2

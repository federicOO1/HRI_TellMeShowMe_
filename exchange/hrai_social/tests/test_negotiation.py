"""Interaction 5b: a refusal caused by a person's restriction becomes a negotiation."""
from datetime import date, datetime, time

import pytest

from hrai_social.knowledge import RuleLayer
from hrai_social.knowledge.alternatives import DECLINED
from hrai_social.memory import Memory, Procedure, Step
from hrai_social.models import Action, ActionType, Interaction, Outcome, WorldObject
from hrai_social.reasoning import DialogueManager, State
from hrai_social.reasoning.negotiation import when
from hrai_social.robot_api import MockRobot
from hrai_social.scenario import (TEA_PROCEDURE, build_alternatives, build_history, build_norms,
                                  build_users, build_world)


def tea():
    return Procedure(TEA_PROCEDURE, owner="nonna", author="luca", aliases=["the usual tea"],
                     steps=[Step(ActionType.PICK, obj="blue_mug"),
                            Step(ActionType.PLACE, obj="blue_mug", target="tray"),
                            Step(ActionType.PICK, obj="tray"),
                            Step(ActionType.HANDOVER, obj="tray", recipient="nonna")])


@pytest.fixture
def memory():
    m = Memory.open(seed_users=build_users().values())
    for ep in build_history():
        m.episodes.add(ep)
    m.procedures.save(tea())
    yield m
    m.close()


@pytest.fixture
def robot():
    r = MockRobot(build_world(), seed=0)
    r.world.clock = time(16, 30)          # tea time: the tea can be offered
    return r


@pytest.fixture
def rules(memory):
    return RuleLayer(memory.profiles.users, build_norms())


@pytest.fixture
def dm(robot, memory, rules):
    return DialogueManager(robot, memory, rules, alternatives=build_alternatives())


def offers(memory, robot, rules, requester="nonna", recipient="nonna", **kw):
    users = memory.profiles.users
    return build_alternatives().offers("cookie_jar", users[requester], users[recipient],
                                       robot.world, memory, rules, **kw)


# --- the knowledge: what may be offered, in which order ---------------------------------------

def test_own_history_first_then_similar_people(memory, robot, rules):
    found = offers(memory, robot, rules)
    assert [(o.item, o.source) for o in found] == [("bowl", "history"), (TEA_PROCEDURE, "similar_people")]
    assert found[0].times == 2 and found[0].last == datetime(2026, 11, 24, 17, 0)
    assert found[1].share == 0.5 and found[1].similar == "people who avoid sugar"


def test_tea_is_not_offered_before_tea_time(memory, robot, rules):
    robot.world.clock = time(11, 0)         # the family rule would only CONFIRM: not offered
    assert [o.item for o in offers(memory, robot, rules)] == ["bowl"]


def test_unknown_procedure_is_not_offered(memory, robot, rules):
    memory.procedures.delete(TEA_PROCEDURE)
    assert [o.item for o in offers(memory, robot, rules)] == ["bowl"]


def test_declined_before_goes_last(memory, robot, rules):
    memory.episodes.add(Interaction("nonna", "No", action=Action(ActionType.HANDOVER, "nonna", obj="bowl",
                                                                  recipient="nonna"),
                                    outcome=Outcome.CANCELLED, feedback=DECLINED + "bowl"))
    assert [o.item for o in offers(memory, robot, rules)] == [TEA_PROCEDURE, "bowl"]


def test_excluded_and_unreachable_items_are_not_offered(memory, robot, rules):
    assert [o.item for o in offers(memory, robot, rules, exclude={"bowl"})] == [TEA_PROCEDURE]
    robot.world.obj("bowl").location = "luca"          # in someone's hands
    assert "bowl" not in [o.item for o in offers(memory, robot, rules)]


def test_luca_asking_for_nonna_uses_her_history(memory, robot, rules):
    found = offers(memory, robot, rules, requester="luca", recipient="nonna")
    assert found[0].item == "bowl" and found[0].source == "history" and found[0].fact


def test_evidence_is_about_the_person_it_is_for(memory, robot, rules):
    # Nonna may not hand over cookies (she is involved), so the robot offers Luca something
    # else: his own history counts, and Nonna's tea is not his to have.
    found = offers(memory, robot, rules, requester="nonna", recipient="luca")
    assert [o.item for o in found] == ["bowl"]
    assert found[0].last == datetime(2026, 11, 26, 13, 0)


def test_nothing_to_offer_without_a_restriction_or_a_need(memory, robot, rules):
    users = memory.profiles.users
    alts = build_alternatives()
    assert alts.offers("cookie_jar", users["luca"], users["luca"], robot.world, memory, rules) == []
    assert alts.offers("knife", users["nonna"], users["luca"], robot.world, memory, rules) == []


@pytest.mark.parametrize("moment, text", [
    (datetime(2026, 12, 4, 9), "earlier today"),
    (datetime(2026, 12, 3, 9), "yesterday"),
    (datetime(2026, 12, 1, 9), "on Tuesday"),
    (datetime(2026, 11, 24, 9), "on the 24th of November"),
    (datetime(2026, 11, 22, 9), "on the 22nd of November"),
    (datetime(2026, 11, 11, 9), "on the 11th of November"),
])
def test_when(moment, text):
    assert when(moment, date(2026, 12, 4)) == text


# --- the dialogue: easy and difficult -------------------------------------------------------------

def test_easy_nonna_accepts_the_first_offer(dm, robot):
    reply = dm.hear("Bring me the cookies", "nonna")
    assert "sugary" in reply.said[0]
    assert reply.said[1].startswith("Shall I bring you the almonds instead? You had them on")
    assert reply.state is State.YES_NO
    reply = dm.hear("Yes", "nonna")
    assert reply.said[0] == "Good choice." and reply.state is State.WAIT_CONSENT   # low trust: preview
    dm.hear("Yes, go ahead", "nonna")
    assert robot.world.obj("bowl").location == "nonna"
    assert robot.world.obj("cookie_jar").location == "kitchen_counter"


def test_easy_the_kid_is_convinced_for_nonna(dm, robot):
    reply = dm.hear("Bring the cookies to Nonna", "luca")
    assert "Shall I bring Nonna the almonds instead? Nonna had them" in reply.said[1]
    assert "Fun fact: almonds are not really nuts" in reply.said[1]       # for a child
    dm.hear("Yes", "luca")
    assert robot.world.obj("bowl").location == "nonna"


def test_no_fun_fact_for_an_adult(dm):
    reply = dm.hear("Bring me the cookies", "nonna")
    assert "Fun fact" not in reply.said[1]


def test_difficult_two_offers_then_holding_firm(dm, robot, memory):
    dm.hear("Could you bring me the cookies?", "nonna")
    reply = dm.hear("No", "nonna")
    assert reply.said == ["Then shall I make you a cup of tea without sugar instead? "
                          "5 in 10 people who avoid sugar choose that."]
    reply = dm.hear("No, I want the cookies", "nonna")
    assert reply.said == ["I'm sorry, Nonna, I really can't bring you the cookies. "
                          "If you change your mind, just ask me for the almonds."]
    assert reply.state is State.IDLE
    feedback = [e.feedback for e in memory.episodes.recent("nonna", 3)]
    assert feedback == ["insisted", DECLINED + TEA_PROCEDURE, DECLINED + "bowl"]
    reply = dm.hear("Bring me the cookies", "nonna")        # again: no nagging, no repeat
    assert len(reply.said) == 1 and reply.state is State.IDLE
    assert "negotiation: nothing left to offer" in reply.events
    assert robot.world.obj("cookie_jar").location == "kitchen_counter"


def test_all_offers_declined(dm):
    dm.hear("Bring me the cookies", "nonna")
    dm.hear("No", "nonna")
    reply = dm.hear("No thanks", "nonna")
    assert reply.said == ["All right. If you change your mind, just ask me for the almonds."]
    assert reply.state is State.IDLE


def test_insisting_at_the_first_offer(dm):
    dm.hear("Bring me the cookies", "nonna")
    reply = dm.hear("I want the cookies", "nonna")
    assert reply.said[0].startswith("I'm sorry, Nonna, I really can't bring you the cookies.")


def test_naming_an_offer_accepts_it(dm, robot):
    dm.hear("Bring me the cookies", "nonna")
    reply = dm.hear("The almonds, please", "nonna")
    assert "negotiation: accepted bowl" in reply.events


def test_accepting_the_tea_runs_the_routine(dm, robot):
    dm.hear("Bring me the cookies", "nonna")
    dm.hear("No", "nonna")
    reply = dm.hear("Yes", "nonna")
    assert reply.said[0] == "Good, I'll make you a cup of tea without sugar."
    assert robot.world.obj("tray").location == "nonna"


def test_a_new_request_ends_the_negotiation(dm, robot):
    dm.hear("Bring me the cookies", "nonna")
    dm.hear("Bring me my mug", "nonna")
    assert dm.question is None or dm.question.kind != "negotiate"


def test_child_safety_still_offers_a_call_not_an_alternative(dm):
    reply = dm.hear("Give me the knife", "luca")
    assert reply.said[1] == "Shall I ask Nonna?"


# --- refuse before asking "which one?" ------------------------------------------------------

def test_no_question_when_every_candidate_is_forbidden(dm, robot):
    robot.world.objects["bread_knife"] = WorldObject("bread_knife", "knife", "kitchen_table",
                                                     properties={"sharp"})
    reply = dm.hear("Give me the knife", "luca")
    assert not any("Which one" in s for s in reply.said)
    assert "you are a child" in reply.said[0]
    assert "rule layer before asking: none allowed" in reply.events


def test_forbidden_candidate_dropped_before_asking(dm, robot):
    robot.world.objects["butter_knife"] = WorldObject("butter_knife", "knife", "kitchen_table")
    reply = dm.hear("Give me the knife", "luca")
    assert not any("Which one" in s for s in reply.said)
    assert "rule layer before asking: butter_knife allowed" in reply.events
    assert robot.world.obj("butter_knife").location == "luca"
    assert robot.world.obj("knife").location == "kitchen_table"

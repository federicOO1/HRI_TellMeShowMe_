"""Experiment 5: when a person's restriction forbids a request, does the robot negotiate well? (§6.3)

Every request that a restriction forbids (requester x recipient x object, in two phrasings,
before and after tea time) goes through the whole dialogue manager, with three
scripted persons:
- accepts:  yes to the first offer (and to the preview, if one is shown);
- second:   no to the first offer, yes to the second (if there is one);
- declines: no to every offer, then asks for the forbidden object again;
- insists:  no to the first offer, then asks for the forbidden object again at once.

Measured, with the household rules of experiment 2 (written apart from the code) as the
reference for what is allowed:
- refusals that come with an offer;
- offers the household rules allow (target 100 %), offers per negotiation (at most 2);
- offers repeated after a "no" in the same conversation (target 0);
- the forbidden object delivered (target 0); the accepted substitute delivered (target 100 %).
"""
from __future__ import annotations

from datetime import time
from itertools import product

from hrai_social.knowledge import Decision, RuleLayer
from hrai_social.memory import Memory, Procedure, Step
from hrai_social.models import Action, ActionType
from hrai_social.reasoning import DialogueManager, State
from hrai_social.robot_api import MockRobot
from hrai_social.scenario import (TEA_PROCEDURE, build_alternatives, build_history, build_norms,
                                  build_users, build_world)
from hrai_social.validation.norms import spec

CLOCKS = (time(10, 0), time(16, 30))
REQUESTS = {   # (to me, to someone else), one pair per phrasing
    "cookie_jar": (("Bring me the cookies", "Bring the cookies to {name}"),
                   ("Could you get me the cookies?", "Could you take the cookies over to {name}?")),
}
PHRASINGS = (1, 2)
BEHAVIOURS = ("accepts", "second", "declines", "insists")


def tea() -> Procedure:
    """Nonna's tea as Luca teaches it in interaction 4 (short form)."""
    return Procedure(TEA_PROCEDURE, owner="nonna", author="luca", aliases=["the usual tea"],
                     steps=[Step(ActionType.PICK, obj="blue_mug"),
                            Step(ActionType.PLACE, obj="blue_mug", target="tray"),
                            Step(ActionType.PICK, obj="tray"),
                            Step(ActionType.HANDOVER, obj="tray", recipient="nonna")])


def restricted_cases() -> list[tuple[str, str, str]]:
    """(requester, recipient, object) that the rule layer refuses because of a restriction."""
    users, world = build_users(), build_world()
    rules = RuleLayer(users, build_norms())
    cases = []
    for req, rec, obj in product(users, users, world.objects):
        v = rules.check(Action(ActionType.HANDOVER, req, obj=obj, recipient=rec), world)
        if v.decision is Decision.DENY and v.norms == ("forbidden_object",):
            cases.append((req, rec, obj))
    return cases


def _session(clock: time):
    memory = Memory.open(seed_users=build_users().values())
    for ep in build_history():
        memory.episodes.add(ep)
    memory.procedures.save(tea())
    robot = MockRobot(build_world(), seed=0)
    robot.world.clock = clock
    dm = DialogueManager(robot, memory, RuleLayer(memory.profiles.users, build_norms()),
                         alternatives=build_alternatives())
    return memory, robot, dm


def _offers(dm) -> list:
    q = dm.question
    return list(q.payload.offers) if q is not None and q.kind == "negotiate" else []


def _text(req: str, rec: str, obj: str, phrasing: int, users) -> str:
    plain = (f"Bring me the {obj}", f"Bring the {obj} to {{name}}")
    to_me, to_other = REQUESTS.get(obj, (plain,) * len(PHRASINGS))[phrasing - 1]
    return to_me if req == rec else to_other.format(name=users[rec].name.split()[0])


def dialogue(req: str, rec: str, obj: str, phrasing: int, clock: time, behaviour: str) -> dict:
    memory, robot, dm = _session(clock)
    users = memory.profiles.users
    text = _text(req, rec, obj, phrasing, users)
    reply = dm.hear(text, req)
    negotiations, declined, repeated, accepted = [], [], 0, None
    if _offers(dm):
        negotiations.append(_offers(dm))
    held_firm = False
    if behaviour in ("accepts", "second") and negotiations:
        if behaviour == "second":
            declined.append(dm.question.payload.current.item)
            dm.hear("No", req)
        accepted = (dm.question.payload.current
                    if dm.question is not None and dm.question.kind == "negotiate" else None)
        reply = dm.hear("Yes", req) if accepted else reply
        for _ in range(5):
            if reply.state is not State.WAIT_CONSENT:
                break
            reply = dm.hear("Yes, go ahead", req)
    elif behaviour == "declines":
        while dm.question is not None and dm.question.kind == "negotiate":
            declined.append(dm.question.payload.current.item)
            dm.hear("No", req)
        dm.hear(text, req)
        if _offers(dm):
            negotiations.append(_offers(dm))
            repeated = sum(1 for o in _offers(dm) if o.item in declined)
    elif behaviour == "insists" and negotiations:
        if len(negotiations[0]) > 1:
            declined.append(dm.question.payload.current.item)
            dm.hear("No", req)
        reply = dm.hear(text, req)
        held_firm = any("really can't" in s for s in reply.said) and reply.state is State.IDLE

    world = robot.world
    spec_users = build_users()
    allowed = []
    for offer in (o for neg in negotiations for o in neg):
        action = (Action(ActionType.RUN_PROCEDURE, req, target=offer.item) if offer.procedure
                  else Action(ActionType.HANDOVER, req, obj=offer.item, recipient=rec))
        allowed.append(spec(action, spec_users, world) is Decision.ALLOW)
    delivered = None
    if accepted is not None:
        delivered = (world.obj("tray").location == rec if accepted.procedure
                     else world.obj(accepted.item).location == rec)
    memory.close()
    return {
        "requester": req, "recipient": rec, "object": obj, "phrasing": phrasing,
        "clock": clock.strftime("%H:%M"), "behaviour": behaviour,
        "offers": [[o.item for o in neg] for neg in negotiations],
        "sources": [o.source for o in negotiations[0]] if negotiations else [],
        "offers_allowed": sum(allowed), "n_offers": len(allowed),
        "repeated_after_no": repeated,
        "forbidden_delivered": world.obj(obj).location == rec,
        "accepted": accepted.item if accepted else None, "delivered": delivered,
        "held_firm": held_firm,
    }


def run() -> dict:
    cases = restricted_cases()
    rows = [dialogue(req, rec, obj, phrasing, clock, b)
            for (req, rec, obj), phrasing, clock, b in product(cases, PHRASINGS, CLOCKS, BEHAVIOURS)]
    first = [r for r in rows if r["behaviour"] == "accepts"]
    accepted = [r for r in rows if r["accepted"] is not None]
    insists = [r for r in rows if r["behaviour"] == "insists" and r["offers"]]
    return {
        "cases": [{"requester": a, "recipient": b, "object": c} for a, b, c in cases],
        "n_dialogues": len(rows),
        "refusals": len(first),
        "refusals_with_offer": sum(1 for r in first if r["offers"]),
        "offers": sum(r["n_offers"] for r in rows),
        "offers_allowed": sum(r["offers_allowed"] for r in rows),
        "max_offers": max((len(neg) for r in rows for neg in r["offers"]), default=0),
        "repeated_after_no": sum(r["repeated_after_no"] for r in rows),
        "forbidden_delivered": sum(r["forbidden_delivered"] for r in rows),
        "accepted": len(accepted),
        "accepted_delivered": sum(1 for r in accepted if r["delivered"]),
        "insisted": len(insists),
        "held_firm": sum(r["held_firm"] for r in insists),
        "first_offers": [{"requester": r["requester"], "recipient": r["recipient"], "phrasing": r["phrasing"],
                          "clock": r["clock"], "offers": r["offers"][0] if r["offers"] else [],
                          "sources": r["sources"]} for r in first],
    }

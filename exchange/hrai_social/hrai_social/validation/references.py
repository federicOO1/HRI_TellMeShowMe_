"""Experiment 1: which object does a request refer to? (report §6.3, hypothesis H4)

Hand-labelled requests, in English and Italian, each with the right answer: an object, or
ASK when only the person knows ("that cup" without a gesture, "a mug" from someone with no
habit). Each request goes through the whole dialogue manager (intent, reference resolution
with the seeded family history, gesture), on a fresh world and memory, and the object the
robot acts on, or its question, is read from its inner state. It is compared with a baseline
that picks at random among the matching objects and never asks.

The error that matters most is a *wrong object*: acting on a guess. An unnecessary question
costs a turn; a wrong object costs trust.
"""
from __future__ import annotations

from dataclasses import dataclass

import re

from hrai_social.knowledge import RuleLayer
from hrai_social.memory import Memory
from hrai_social.reasoning.dialogue import DialogueManager
from hrai_social.reasoning.intents import object_ref
from hrai_social.reasoning.resolver import candidates
from hrai_social.robot_api import MockRobot
from hrai_social.scenario import build_history, build_norms, build_users, build_world

ASK = "ASK"


@dataclass(frozen=True)
class Case:
    speaker: str
    text: str
    expected: str               # object name or ASK
    kind: str                   # explicit | possessive | habit/preference | deictic | deictic+gesture | unknown word
    pointing: str | None = None


CASES: tuple[Case, ...] = (
    # Nonna: owns the blue mug, prefers it, got it three times last week
    Case("nonna", "Bring me the red mug", "red_mug", "explicit"),
    Case("nonna", "Portami la tazza rossa", "red_mug", "explicit"),
    Case("nonna", "Bring me the blue cup", "blue_mug", "explicit"),
    Case("nonna", "Give me the teapot", "teapot", "explicit"),
    Case("nonna", "Portami la teiera", "teapot", "explicit"),
    Case("nonna", "Bring me the bowl", "bowl", "explicit"),
    Case("nonna", "Dammi la ciotola", "bowl", "explicit"),
    Case("nonna", "Pass me the tray", "tray", "explicit"),
    Case("nonna", "Passami il vassoio", "tray", "explicit"),
    Case("nonna", "Bring me my pills", "pill_box", "explicit"),
    Case("nonna", "Portami le medicine", "pill_box", "explicit"),
    Case("nonna", "Bring me the cookies", "cookie_jar", "explicit"),
    Case("nonna", "Portami i biscotti", "cookie_jar", "explicit"),
    Case("nonna", "Give me the knife", "knife", "explicit"),
    Case("nonna", "Passami il coltello", "knife", "explicit"),
    Case("nonna", "Bring me my mug", "blue_mug", "possessive"),
    Case("nonna", "Portami la mia tazza", "blue_mug", "possessive"),
    Case("nonna", "My cup, please", "blue_mug", "possessive"),
    Case("nonna", "Bring me a mug", "blue_mug", "habit/preference"),
    Case("nonna", "Portami una tazza", "blue_mug", "habit/preference"),
    Case("nonna", "A cup, please", "blue_mug", "habit/preference"),
    Case("nonna", "Bring me that cup", ASK, "deictic"),
    Case("nonna", "Portami quella tazza", ASK, "deictic"),
    Case("nonna", "Bring me that cup", "red_mug", "deictic+gesture", "red_mug"),
    Case("nonna", "Portami quella tazza", "blue_mug", "deictic+gesture", "blue_mug"),
    Case("nonna", "Bring me that", "teapot", "deictic+gesture", "teapot"),
    Case("nonna", "Portami quello", "bowl", "deictic+gesture", "bowl"),
    # Luca: no mug of his own, no mug habit, got the bowl twice
    Case("luca", "Give me the bowl", "bowl", "explicit"),
    Case("luca", "Dammi la ciotola", "bowl", "explicit"),
    Case("luca", "Bring me the blue mug", "blue_mug", "explicit"),
    Case("luca", "Portami la tazza blu", "blue_mug", "explicit"),
    Case("luca", "Give me the red cup", "red_mug", "explicit"),
    Case("luca", "Passami la tazza rossa", "red_mug", "explicit"),
    Case("luca", "Bring me the tray", "tray", "explicit"),
    Case("luca", "Give me the knife", "knife", "explicit"),
    Case("luca", "Give me my bowl", "bowl", "possessive"),
    Case("luca", "Bring me a bowl", "bowl", "habit/preference"),
    Case("luca", "Bring me a mug", ASK, "habit/preference"),
    Case("luca", "Portami una tazza", ASK, "habit/preference"),
    Case("luca", "Bring me my mug", ASK, "possessive"),
    Case("luca", "Portami la mia tazza", ASK, "possessive"),
    Case("luca", "Bring me that cup", ASK, "deictic"),
    Case("luca", "Portami quella tazza", ASK, "deictic"),
    Case("luca", "Give me this mug", ASK, "deictic"),
    Case("luca", "Bring me that cup", "blue_mug", "deictic+gesture", "blue_mug"),
    Case("luca", "Portami quella tazza", "red_mug", "deictic+gesture", "red_mug"),
    Case("luca", "Give me that", "bowl", "deictic+gesture", "bowl"),
    Case("luca", "Dammi quella", "tray", "deictic+gesture", "tray"),
    # Words the robot does not know: it must ask, never guess
    Case("luca", "Bring me the green cup", ASK, "unknown word"),
    Case("luca", "Bring me the spoon", ASK, "unknown word"),
    Case("nonna", "Portami il cucchiaio", ASK, "unknown word"),
    Case("nonna", "Bring me the glasses", ASK, "unknown word"),
)


NOT_UNDERSTOOD = "NOT_UNDERSTOOD"


def robot_answer(case: Case) -> tuple[str, list[str]]:
    """What the robot does with the request: an object, ASK, or NOT_UNDERSTOOD."""
    memory = Memory.open(seed_users=build_users().values())
    for ep in build_history():
        memory.episodes.add(ep)
    dm = DialogueManager(MockRobot(build_world(), seed=0), memory,
                         RuleLayer(memory.profiles.users, build_norms()))
    reply = dm.hear(case.text, case.speaker, case.pointing)
    memory.close()
    for e in reply.events:
        if e.startswith("reference:"):
            if "ambiguous" in e:
                return ASK, reply.said
            m = re.search(r"-> (\w+)", e) or re.search(r"reference: (\w+)", e)
            return m.group(1), reply.said
    if any(s.startswith(("What should I bring", "Which one", "I can't see")) for s in reply.said):
        return ASK, reply.said
    return NOT_UNDERSTOOD, reply.said


def baseline_cands(case: Case, world) -> list[str]:
    ref = object_ref(case.text)
    if ref is None:
        return sorted(world.objects)
    return candidates(ref, world) or sorted(world.objects)


def run() -> dict:
    world = build_world()
    rows, tally = [], {"correct object": 0, "correct question": 0, "unnecessary question": 0,
                       "wrong object": 0, "not understood": 0}
    base = {"correct": 0.0, "wrong object": 0.0}
    by_kind: dict[str, list[int]] = {}
    for c in CASES:
        got, said = robot_answer(c)
        if got == NOT_UNDERSTOOD:
            outcome = "not understood"
        elif c.expected == ASK:
            outcome = "correct question" if got == ASK else "wrong object"
        else:
            outcome = ("correct object" if got == c.expected else
                       "unnecessary question" if got == ASK else "wrong object")
        tally[outcome] += 1
        ok = outcome.startswith("correct")
        by_kind.setdefault(c.kind, [0, 0])
        by_kind[c.kind][0] += ok
        by_kind[c.kind][1] += 1
        # Baseline: a uniform guess among the matching objects; when the right answer is
        # ASK, a guess is right only if it happens to be the object the person meant.
        cands = baseline_cands(c, world)
        meant = c.expected if c.expected != ASK else c.pointing
        p_right = (1 / len(cands)) if (meant in cands) else (1 / len(cands) if c.expected == ASK else 0.0)
        base["correct"] += p_right
        base["wrong object"] += 1 - p_right
        rows.append({"speaker": c.speaker, "request": c.text, "gesture": c.pointing, "kind": c.kind,
                     "expected": c.expected, "robot": got, "outcome": outcome,
                     "robot_says": said[0] if said else ""})
    n = len(CASES)
    return {
        "n": n,
        "robot": {k: v for k, v in tally.items()},
        "robot_rates": {k: round(v / n, 3) for k, v in tally.items()},
        "baseline_expected": {k: round(v, 1) for k, v in base.items()},
        "baseline_rates": {k: round(v / n, 3) for k, v in base.items()},
        "by_kind": {k: {"correct": v[0], "n": v[1]} for k, v in by_kind.items()},
        "errors": [r for r in rows if not r["outcome"].startswith("correct")],
        "rows": rows,
    }

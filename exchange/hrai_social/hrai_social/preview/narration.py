"""What the robot says around a preview, adapted to the person's verbosity.

- low verbosity (Luca): a few words;
- normal: the plan description;
- high verbosity (Nonna): the description, why it is asking, and the personal preference used.
"""
from __future__ import annotations

from hrai_social.knowledge import Verdict
from hrai_social.models import ActionType, Plan, User, Verbosity
from hrai_social.preview.gating import GateDecision, GateMode

_VERB = {ActionType.PICK: "Picking up", ActionType.PLACE: "Putting down"}


def _join(reasons: tuple[str, ...]) -> str:
    if len(reasons) <= 1:
        return "".join(reasons)
    return ", ".join(reasons[:-1]) + " and " + reasons[-1]


def narrate(plan: Plan, user: User, gate: GateDecision, used_preference: bool = False) -> str:
    label = plan.obj.replace("_", " ")
    asking = gate.mode is GateMode.ASK
    if user.verbosity is Verbosity.LOW:
        text = f"{_VERB.get(plan.kind, 'Moving')} the {label}."
        return text + " OK?" if asking else text
    description = plan.description
    if used_preference and description.endswith("."):
        description = description[:-1] + ", as you like."
    parts = [description]
    if is_uncertain(user):
        parts.insert(0, "I'm not sure who is speaking.")
    if asking and user.verbosity is Verbosity.HIGH and gate.reasons:
        parts.append(f"I'm showing you first because {_join(gate.reasons)}.")
    if asking:
        parts.append("Shall I go ahead?")
    return " ".join(parts)


def is_uncertain(user: User) -> bool:
    return user.user_id.startswith("uncertain:")


def _to_second_person(reason: str, user: User) -> str:
    """'Luca is a child and ...' said to Luca becomes 'you are a child and ...'."""
    for name in (user.name, user.name.split()[0]):
        if reason.startswith(f"{name} is "):
            return "you are " + reason[len(name) + 4:]
        if reason.startswith(f"{name} "):
            return "you " + reason[len(name) + 1:]
    return reason


def refusal(verdict: Verdict, user: User | None) -> str:
    reason = verdict.reasons[0] if verdict.reasons else "it is not allowed"
    if user is None:
        return "I'm sorry, I don't know you, so I can't do that. I can call someone from the family."
    if is_uncertain(user):
        return ("I'm not sure who is speaking, so I follow the strictest rules, "
                "and I can't do that. Who is asking?")
    reason = _to_second_person(reason, user)
    if user.verbosity is Verbosity.LOW:
        return f"Sorry {user.name}, I can't: {reason}."
    return f"I'm sorry, {user.name}, I can't do that: {reason}."


def acknowledge_fact(label: str, fact: str) -> str:
    return f"Thank you, I didn't know the {label} was {fact}."


def replan_intro(plan: Plan) -> str:
    return f"All right, a new plan. {plan.description}"


ASK_AGAIN = "Shall I go ahead? You can say yes, no, or tell me how to do it."
STOPPED = "OK, I stop."
CANCELLED = "All right, I won't do it. What should I do instead?"
OK_GOING = "OK."

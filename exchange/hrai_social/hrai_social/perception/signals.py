"""Social signals in the user's reply: approval, rejection (possibly with a constraint), stop.

Used while the robot waits for consent on a preview and while it executes:
- STOP interrupts the execution and counts as an interruption in the trust update;
- REJECT with a grasp constraint ("no, by the handle") triggers a re-plan;
- facts ("it's hot") update the world model, the robot could not perceive them.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum

from hrai_social.models import GraspType


class SignalKind(str, Enum):
    APPROVE = "approve"
    REJECT = "reject"
    STOP = "stop"
    NONE = "none"


@dataclass(frozen=True)
class Signal:
    kind: SignalKind
    grasp: GraspType | None = None
    facts: frozenset[str] = field(default_factory=frozenset)


_STOP = r"\b(stop|wait|halt)\b"
_REJECT = r"\b(no|not|don't|dont|wrong)\b"
_APPROVE = r"\b(yes|ok|okay|sure|go ahead|fine)\b"
_GRASP = {
    GraspType.HANDLE: r"\bhandle\b",
    GraspType.TOP: r"\b(from above|from the top)\b",
    GraspType.SIDE: r"\bside\b",
}
_FACTS = {
    "hot": r"\bhot\b",
    "fragile": r"\b(fragile|delicate)\b",
    "sharp": r"\bsharp\b",
}


def interpret(utterance: str) -> Signal:
    text = utterance.lower()
    grasp = next((g for g, rx in _GRASP.items() if re.search(rx, text)), None)
    facts = frozenset(f for f, rx in _FACTS.items() if re.search(rx, text))
    if re.search(_STOP, text):
        return Signal(SignalKind.STOP, grasp, facts)
    if re.search(_REJECT, text) or (grasp is not None and not re.search(_APPROVE, text)):
        return Signal(SignalKind.REJECT, grasp, facts)
    if re.search(_APPROVE, text):
        return Signal(SignalKind.APPROVE, grasp, facts)
    return Signal(SignalKind.NONE, grasp, facts)

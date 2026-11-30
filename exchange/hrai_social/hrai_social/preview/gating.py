"""When does the robot ask before acting? (proposal §4.5)

| trust  | adaptive policy                                    |
|--------|----------------------------------------------------|
| low    | preview and ask for every manipulation             |
| medium | preview and ask only for risky actions             |
| high   | narrate only                                       |

A CONFIRM from the rule layer (someone else's object, uncertain speaker, family rule)
always leads to asking, whatever the trust: norms are not negotiable by trust.
The ALWAYS and NEVER policies are the baselines of the evaluation (H3).
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from hrai_social.knowledge import Decision, Verdict, risk_reasons
from hrai_social.models import MANIPULATION_ACTIONS, Action, TrustLevel, User, WorldState


class GateMode(str, Enum):
    NARRATE = "narrate"   # say what it does, then do it
    ASK = "ask"           # show the preview and wait for consent


class GatingPolicy(str, Enum):
    ADAPTIVE = "adaptive"
    ALWAYS = "always"
    NEVER = "never"


@dataclass(frozen=True)
class GateDecision:
    mode: GateMode
    reasons: tuple[str, ...] = ()
    risks: tuple[str, ...] = ()


LOW_TRUST_REASON = "I show you what I do until you get to know me"


def decide(action: Action, user: User, world: WorldState, verdict: Verdict | None = None,
           policy: GatingPolicy = GatingPolicy.ADAPTIVE) -> GateDecision:
    risks = tuple(risk_reasons(action, world))
    if verdict is not None and verdict.decision is Decision.CONFIRM:
        return GateDecision(GateMode.ASK, verdict.reasons, risks)
    if action.type not in MANIPULATION_ACTIONS:
        return GateDecision(GateMode.NARRATE, (), risks)
    if policy is GatingPolicy.ALWAYS:
        return GateDecision(GateMode.ASK, risks, risks)
    if policy is GatingPolicy.NEVER:
        return GateDecision(GateMode.NARRATE, (), risks)
    level = user.trust_level
    if level is TrustLevel.LOW:
        return GateDecision(GateMode.ASK, risks or (LOW_TRUST_REASON,), risks)
    if level is TrustLevel.MEDIUM and risks:
        return GateDecision(GateMode.ASK, risks, risks)
    return GateDecision(GateMode.NARRATE, (), risks)

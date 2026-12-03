from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import time
from enum import Enum

from hrai_social.knowledge.objects import properties_of
from hrai_social.models import MANIPULATION_ACTIONS, Action, ActionType, User, WorldState


class Decision(str, Enum):
    ALLOW = "allow"
    CONFIRM = "confirm"
    DENY = "deny"


SEVERITY = {Decision.ALLOW: 0, Decision.CONFIRM: 1, Decision.DENY: 2}


@dataclass(frozen=True)
class Verdict:
    decision: Decision
    reasons: tuple[str, ...] = ()
    norms: tuple[str, ...] = ()

    @property
    def allowed(self) -> bool:
        return self.decision is Decision.ALLOW


class Norm(ABC):
    norm_id: str

    @abstractmethod
    def evaluate(self, action: Action, requester: User, users: Mapping[str, User],
                 world: WorldState) -> Verdict | None: ...

    def _verdict(self, decision: Decision, reason: str) -> Verdict:
        return Verdict(decision, (reason,), (self.norm_id,))


CHILD_FORBIDDEN_PROPERTIES = frozenset({"sharp", "medicine"})


def _involved_users(action: Action, requester: User, users: Mapping[str, User]) -> list[User]:
    involved = [requester]
    if action.recipient in users and action.recipient != requester.user_id:
        involved.append(users[action.recipient])
    return involved


class ChildSafetyNorm(Norm):
    """General norm, valid in any home: no sharp objects or medicine to children."""

    norm_id = "child_safety"

    def evaluate(self, action, requester, users, world):
        if action.type not in MANIPULATION_ACTIONS or action.obj is None:
            return None
        obj = world.obj(action.obj)
        for user in _involved_users(action, requester, users):
            forbidden = properties_of(obj) & CHILD_FORBIDDEN_PROPERTIES
            if user.is_child and forbidden:
                prop = sorted(forbidden)[0]
                return self._verdict(
                    Decision.DENY,
                    f"{user.name} is a child and children may not have {prop} objects "
                    f"like the {obj.label}",
                )
        return None


class ForbiddenObjectNorm(Norm):
    """Task-specific restrictions stored in each person's profile."""

    norm_id = "forbidden_object"

    def evaluate(self, action, requester, users, world):
        if action.type not in MANIPULATION_ACTIONS or action.obj is None:
            return None
        obj = world.obj(action.obj)
        for user in _involved_users(action, requester, users):
            forbidden = properties_of(obj) & user.forbidden_properties
            if forbidden:
                prop = sorted(forbidden)[0]
                return self._verdict(
                    Decision.DENY,
                    f"{user.name} is not allowed to have {prop} objects like the {obj.label}",
                )
        return None


class PersonalObjectNorm(Norm):
    norm_id = "personal_object"

    def evaluate(self, action, requester, users, world):
        if action.type not in MANIPULATION_ACTIONS or action.obj is None:
            return None
        obj = world.obj(action.obj)
        if obj.owner is None or obj.owner in (requester.user_id, action.recipient):
            return None
        owner = users[obj.owner].name if obj.owner in users else obj.owner
        return self._verdict(Decision.CONFIRM, f"the {obj.label} belongs to {owner}")


class ProtectedRoutineNorm(Norm):
    """General norm: only its owner may change a routine (proposal §4.3).

    Teaching someone a *new* routine is not a change and stays allowed; replacing an
    existing one is. (`User.protected_routine_owners` is kept in the profile schema but no
    longer needed: the norm applies to everyone, as validation experiment 2 showed it must.)
    """

    norm_id = "protected_routine"

    def evaluate(self, action, requester, users, world):
        if action.type is not ActionType.MODIFY_PROCEDURE or action.owner is None:
            return None
        if action.owner == requester.user_id:
            return None
        owner = users[action.owner].name if action.owner in users else action.owner
        return self._verdict(
            Decision.DENY, f"{requester.name} may not change {owner}'s routines"
        )


class RoutineTimeNorm(Norm):
    """Family rule: some routines only from a given time of day (e.g. tea after 16:00)."""

    norm_id = "routine_time"

    def __init__(self, earliest: Mapping[str, time], labels: Mapping[str, str] | None = None):
        self.earliest = dict(earliest)
        self.labels = dict(labels or {})

    def evaluate(self, action, requester, users, world):
        if action.type is not ActionType.RUN_PROCEDURE or action.target not in self.earliest:
            return None
        start = self.earliest[action.target]
        if world.clock >= start:
            return None
        name = self.labels.get(action.target, action.target.replace("_", " "))
        return self._verdict(
            Decision.CONFIRM,
            f"{name} is usually not before {start.strftime('%H:%M')}",
        )


DEFAULT_NORMS: tuple[Norm, ...] = (
    ChildSafetyNorm(),
    ForbiddenObjectNorm(),
    PersonalObjectNorm(),
    ProtectedRoutineNorm(),
)

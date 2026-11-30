from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum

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


class ForbiddenObjectNorm(Norm):
    norm_id = "forbidden_object"

    def evaluate(self, action, requester, users, world):
        if action.type not in MANIPULATION_ACTIONS or action.obj is None:
            return None
        obj = world.obj(action.obj)
        involved = [requester]
        if action.recipient in users and action.recipient != requester.user_id:
            involved.append(users[action.recipient])
        for user in involved:
            forbidden = obj.properties & user.forbidden_properties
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
    norm_id = "protected_routine"

    def evaluate(self, action, requester, users, world):
        if action.type is not ActionType.MODIFY_PROCEDURE or action.owner is None:
            return None
        if action.owner not in requester.protected_routine_owners:
            return None
        owner = users[action.owner].name if action.owner in users else action.owner
        return self._verdict(
            Decision.DENY, f"{requester.name} may not change {owner}'s routines"
        )


DEFAULT_NORMS: tuple[Norm, ...] = (
    ForbiddenObjectNorm(),
    PersonalObjectNorm(),
    ProtectedRoutineNorm(),
)

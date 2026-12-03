from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from hrai_social.models.world import GraspType


class ActionType(str, Enum):
    NAVIGATE = "navigate"
    PICK = "pick"
    PLACE = "place"
    HANDOVER = "handover"
    LOOK_AT = "look_at"
    SAY = "say"
    ASK = "ask"
    REFUSE = "refuse"
    NOTIFY = "notify"
    RUN_PROCEDURE = "run_procedure"
    MODIFY_PROCEDURE = "modify_procedure"


MANIPULATION_ACTIONS = frozenset({ActionType.PICK, ActionType.PLACE, ActionType.HANDOVER})


@dataclass(frozen=True)
class Action:
    type: ActionType
    requested_by: str
    obj: str | None = None
    target: str | None = None
    recipient: str | None = None
    owner: str | None = None
    text: str | None = None


@dataclass
class Plan:
    kind: ActionType
    obj: str
    target: str | None = None
    grasp: GraspType | None = None
    approach: str = ""
    description: str = ""
    waypoints: list[tuple[float, float, float]] = field(default_factory=list)
    # What the backend planned, kept until execute() (RosRobot: the arm's trajectories).
    motion: object = field(default=None, repr=False, compare=False)


@dataclass
class ActionResult:
    success: bool
    message: str = ""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

from hrai_social.models.action import Action


class Outcome(str, Enum):
    SUCCESS = "success"
    FAILURE = "failure"
    REFUSED = "refused"
    CANCELLED = "cancelled"
    CLARIFIED = "clarified"


@dataclass
class Interaction:
    user_id: str
    utterance: str
    timestamp: datetime = field(default_factory=datetime.now)
    action: Action | None = None
    outcome: Outcome | None = None
    feedback: str | None = None

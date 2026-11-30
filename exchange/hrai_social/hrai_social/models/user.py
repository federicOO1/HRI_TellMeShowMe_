from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

LOW_TRUST_THRESHOLD = 0.4
HIGH_TRUST_THRESHOLD = 0.7
CHILD_AGE_LIMIT = 14


class TrustLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class Expertise(str, Enum):
    NOVICE = "novice"
    EXPERT = "expert"


class Verbosity(str, Enum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, value))


@dataclass
class User:
    user_id: str
    name: str
    age: int
    trust: float = 0.5
    expertise: Expertise = Expertise.NOVICE
    verbosity: Verbosity = Verbosity.NORMAL
    preferences: dict[str, str] = field(default_factory=dict)
    forbidden_properties: set[str] = field(default_factory=set)
    protected_routine_owners: set[str] = field(default_factory=set)

    def __post_init__(self) -> None:
        self.trust = _clamp(self.trust)

    @property
    def trust_level(self) -> TrustLevel:
        if self.trust < LOW_TRUST_THRESHOLD:
            return TrustLevel.LOW
        if self.trust > HIGH_TRUST_THRESHOLD:
            return TrustLevel.HIGH
        return TrustLevel.MEDIUM

    @property
    def is_child(self) -> bool:
        return self.age < CHILD_AGE_LIMIT

    def adjust_trust(self, delta: float) -> float:
        self.trust = _clamp(self.trust + delta)
        return self.trust

    def preference(self, key: str, default: str | None = None) -> str | None:
        return self.preferences.get(key, default)

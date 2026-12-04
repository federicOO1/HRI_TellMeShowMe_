"""Long-term memory of the robot: user models, episodes and taught procedures.

    memory = Memory.open("~/.hrai_social/memory.db", seed_users=build_users().values())
    rules = RuleLayer(memory.profiles.users, build_norms())   # same User objects
"""
from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from hrai_social.memory.database import Database
from hrai_social.memory.episodic import EpisodicMemory
from hrai_social.memory.procedural import Procedure, ProceduralMemory, Step
from hrai_social.memory.user_profiles import (
    LEGACY_TRUST,
    TrustEvent,
    TrustParams,
    TrustRecord,
    UserProfiles,
)
from hrai_social.models import User


class Memory:
    def __init__(self, db: Database, params: TrustParams = TrustParams()):
        self.db = db
        self.profiles = UserProfiles(db, params)
        self.episodes = EpisodicMemory(db)
        self.procedures = ProceduralMemory(db)

    @classmethod
    def open(cls, path: str | Path = ":memory:", seed_users: Iterable[User] = (),
             params: TrustParams = TrustParams()) -> Memory:
        path = Path(path).expanduser() if str(path) != ":memory:" else path
        memory = cls(Database(path), params)
        memory.profiles.seed(seed_users)
        return memory

    def snapshot(self, user_id: str, episodes: int = 5) -> dict:
        """JSON-serialisable view of what the robot knows about a person (report §6.2)."""
        user = self.profiles.get(user_id)
        if user is None:
            return {"user_id": user_id, "known": False}
        return {
            "user_id": user.user_id,
            "known": True,
            "name": user.name,
            "age": user.age,
            "trust": round(user.trust, 3),
            "trust_level": user.trust_level.value,
            "verbosity": user.verbosity.value,
            "preferences": dict(sorted(user.preferences.items())),
            "restrictions": sorted(user.forbidden_properties),
            "trust_history": [
                {"event": r.event.value, "delta": round(r.delta, 3),
                 "trust_after": round(r.trust_after, 3), "note": r.note}
                for r in self.profiles.trust_history(user_id)
            ],
            "recent_episodes": [
                {"utterance": e.utterance,
                 "action": e.action.type.value if e.action else None,
                 "object": (e.action.obj or e.action.target) if e.action else None,
                 "outcome": e.outcome.value if e.outcome else None,
                 "feedback": e.feedback}
                for e in self.episodes.recent(user_id, episodes)
            ],
            "procedures_owned": [p.name for p in self.procedures.all() if p.owner == user_id],
        }

    def close(self) -> None:
        self.db.close()


__all__ = [
    "Database",
    "LEGACY_TRUST",
    "EpisodicMemory",
    "Memory",
    "Procedure",
    "ProceduralMemory",
    "Step",
    "TrustEvent",
    "TrustParams",
    "TrustRecord",
    "UserProfiles",
]

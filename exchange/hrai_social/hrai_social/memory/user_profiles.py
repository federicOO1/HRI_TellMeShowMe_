"""Persistent user models: trust, preferences, restrictions.

The trust update of the proposal (§4.3):
    trust <- clip(trust + a*approvals - b*rejections - c*interruptions + d*explicit statements)
is applied one event at a time, and every event is logged with the resulting trust, so the
report can show how trust evolved (§6.2) and the evaluation can relate it to reliability (H2).
"""
from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from hrai_social.memory.database import Database
from hrai_social.models import Expertise, User, Verbosity


class TrustEvent(str, Enum):
    APPROVAL = "approval"            # user approved a preview
    REJECTION = "rejection"          # user rejected a preview: the proposal was wrong
    CORRECTION = "correction"        # user added context ("it's hot, by the handle"): not a robot error
    INTERRUPTION = "interruption"    # user said stop / wait during execution
    MORE_AUTONOMY = "more_autonomy"  # "you can just do it"
    LESS_AUTONOMY = "less_autonomy"  # "always ask me first"


@dataclass(frozen=True)
class TrustParams:
    """Calibrated so that trust follows the robot's reliability (validation experiment 4).

    An error weighs four times an approval: trust rises only while the robot is wrong in
    less than about one proposal in five (0.03 x 0.8 = 0.12 x 0.2), and falls below that,
    so the previews come back when the robot becomes unreliable. A correction that only
    adds context ("it's hot, take it by the handle") is not a robot error and costs little:
    in interaction 2, correction then approval leaves Nonna's trust slightly higher.
    Explicit statements move trust across a gating threshold at once.
    The first version (approval +0.08, rejection -0.05, interruption -0.10) let trust rise
    at a 30 % error rate; it is kept as LEGACY_TRUST for the comparison in the report.
    """
    approval: float = 0.03
    rejection: float = 0.12
    correction: float = 0.02
    interruption: float = 0.15
    explicit: float = 0.30

    def delta(self, event: TrustEvent) -> float:
        return {
            TrustEvent.APPROVAL: self.approval,
            TrustEvent.REJECTION: -self.rejection,
            TrustEvent.CORRECTION: -self.correction,
            TrustEvent.INTERRUPTION: -self.interruption,
            TrustEvent.MORE_AUTONOMY: self.explicit,
            TrustEvent.LESS_AUTONOMY: -self.explicit,
        }[event]


LEGACY_TRUST = TrustParams(approval=0.08, rejection=0.05, correction=0.05, interruption=0.10)


@dataclass(frozen=True)
class TrustRecord:
    timestamp: datetime
    event: TrustEvent
    delta: float
    trust_after: float
    note: str | None


class UserProfiles:
    """Loads every profile once and keeps the same User objects in `users`, so the rule
    layer and the reasoner always see the current state. Every change is written through."""

    def __init__(self, db: Database, params: TrustParams = TrustParams()):
        self.db = db
        self.params = params
        self.users: dict[str, User] = {r["user_id"]: _row_to_user(r)
                                       for r in db.query("SELECT * FROM users")}

    def seed(self, users: Iterable[User]) -> None:
        """Insert the initial profiles, only those not already stored."""
        for user in users:
            if user.user_id not in self.users:
                self.save(user)

    def get(self, user_id: str) -> User | None:
        return self.users.get(user_id)

    def save(self, user: User) -> None:
        with self.db.transaction() as c:
            c.execute(
                "INSERT OR REPLACE INTO users VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (user.user_id, user.name, user.age, user.trust, user.expertise.value,
                 user.verbosity.value, json.dumps(user.preferences, sort_keys=True),
                 json.dumps(sorted(user.forbidden_properties)),
                 json.dumps(sorted(user.protected_routine_owners))),
            )
        self.users[user.user_id] = user

    def record(self, user_id: str, event: TrustEvent, note: str | None = None,
               when: datetime | None = None) -> float:
        """Apply one trust event, persist it, and return the new trust."""
        user = self._require(user_id)
        before = user.trust
        after = user.adjust_trust(self.params.delta(event))
        with self.db.transaction() as c:
            c.execute("UPDATE users SET trust = ? WHERE user_id = ?", (after, user_id))
            c.execute(
                "INSERT INTO trust_events (timestamp, user_id, event, delta, trust_after, note) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                ((when or datetime.now()).isoformat(), user_id, event.value, after - before,
                 after, note),
            )
        return after

    def trust_history(self, user_id: str) -> list[TrustRecord]:
        rows = self.db.query(
            "SELECT * FROM trust_events WHERE user_id = ? ORDER BY id", (user_id,))
        return [TrustRecord(datetime.fromisoformat(r["timestamp"]), TrustEvent(r["event"]),
                            r["delta"], r["trust_after"], r["note"]) for r in rows]

    def learn_preference(self, user_id: str, key: str, value: str) -> None:
        """Store a personal preference, e.g. ("grasp.mug", "handle") for Nonna."""
        user = self._require(user_id)
        user.preferences[key] = value
        self.save(user)

    def _require(self, user_id: str) -> User:
        user = self.users.get(user_id)
        if user is None:
            raise KeyError(f"unknown user '{user_id}'")
        return user


def _row_to_user(r) -> User:
    return User(
        user_id=r["user_id"],
        name=r["name"],
        age=r["age"],
        trust=r["trust"],
        expertise=Expertise(r["expertise"]),
        verbosity=Verbosity(r["verbosity"]),
        preferences=json.loads(r["preferences"]),
        forbidden_properties=set(json.loads(r["forbidden_properties"])),
        protected_routine_owners=set(json.loads(r["protected_routine_owners"])),
    )

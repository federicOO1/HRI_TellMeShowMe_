"""Procedural memory: tasks taught by verbal coaching ("Nonna's tea").

A procedure is a named sequence of primitive steps, with an owner (whose routine it is),
an author (who taught it), the phrases that recall it, and who may run it. Storing it does
not check norms: changing an existing procedure goes through the rule layer first
(ActionType.MODIFY_PROCEDURE, ProtectedRoutineNorm).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime

from hrai_social.memory.database import Database
from hrai_social.models import Action, ActionType


@dataclass(frozen=True)
class Step:
    type: ActionType
    obj: str | None = None
    target: str | None = None
    recipient: str | None = None

    def as_action(self, requested_by: str) -> Action:
        return Action(self.type, requested_by, obj=self.obj, target=self.target,
                      recipient=self.recipient)


@dataclass
class Procedure:
    name: str
    owner: str
    author: str
    steps: list[Step]
    aliases: list[str] = field(default_factory=list)
    allowed_users: set[str] = field(default_factory=set)  # empty = everyone
    created: datetime = field(default_factory=datetime.now)
    updated: datetime = field(default_factory=datetime.now)

    def can_run(self, user_id: str) -> bool:
        return not self.allowed_users or user_id in self.allowed_users


def _normalise(text: str) -> str:
    return " ".join(re.findall(r"[a-zàèéìòù']+", text.lower()))


class ProceduralMemory:
    def __init__(self, db: Database):
        self.db = db

    def exists(self, name: str) -> bool:
        return bool(self.db.query("SELECT 1 FROM procedures WHERE name = ?", (name,)))

    def save(self, proc: Procedure) -> None:
        if self.exists(proc.name):
            proc.updated = datetime.now()
        steps = [{"type": s.type.value, "obj": s.obj, "target": s.target,
                  "recipient": s.recipient} for s in proc.steps]
        with self.db.transaction() as c:
            c.execute(
                "INSERT OR REPLACE INTO procedures VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (proc.name, proc.owner, proc.author, json.dumps(steps), json.dumps(proc.aliases),
                 json.dumps(sorted(proc.allowed_users)), proc.created.isoformat(),
                 proc.updated.isoformat()),
            )

    def get(self, name: str) -> Procedure | None:
        rows = self.db.query("SELECT * FROM procedures WHERE name = ?", (name,))
        return _row_to_procedure(rows[0]) if rows else None

    def all(self) -> list[Procedure]:
        return [_row_to_procedure(r) for r in self.db.query("SELECT * FROM procedures ORDER BY name")]

    def delete(self, name: str) -> None:
        with self.db.transaction() as c:
            c.execute("DELETE FROM procedures WHERE name = ?", (name,))

    def match(self, utterance: str) -> Procedure | None:
        """Procedure whose name or one of its aliases appears in the utterance.

        The longest matching phrase wins ("the usual tea" over "tea").
        """
        text = f" {_normalise(utterance)} "
        best, best_len = None, 0
        for proc in self.all():
            for phrase in [proc.name.replace("_", " "), *proc.aliases]:
                p = _normalise(phrase)
                if p and f" {p} " in text and len(p) > best_len:
                    best, best_len = proc, len(p)
        return best


def _row_to_procedure(r) -> Procedure:
    steps = [Step(ActionType(s["type"]), s["obj"], s["target"], s["recipient"])
             for s in json.loads(r["steps"])]
    return Procedure(
        name=r["name"],
        owner=r["owner"],
        author=r["author"],
        steps=steps,
        aliases=json.loads(r["aliases"]),
        allowed_users=set(json.loads(r["allowed_users"])),
        created=datetime.fromisoformat(r["created"]),
        updated=datetime.fromisoformat(r["updated"]),
    )

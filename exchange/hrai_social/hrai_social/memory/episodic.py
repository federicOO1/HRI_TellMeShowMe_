"""Episodic memory: what happened, with whom, and how it went.

Besides being the robot's history (shown in the report), it answers "as usual" questions:
which object of a category a person usually gets ("my mug" -> "the blue one, as usual?").
"""
from __future__ import annotations

import json
from collections import Counter
from dataclasses import asdict
from datetime import datetime

from hrai_social.memory.database import Database
from hrai_social.models import Action, ActionType, Interaction, Outcome, WorldState


class EpisodicMemory:
    def __init__(self, db: Database):
        self.db = db

    def add(self, episode: Interaction) -> int:
        action = episode.action
        with self.db.transaction() as c:
            cur = c.execute(
                "INSERT INTO episodes (timestamp, user_id, utterance, action, obj, outcome, feedback) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (episode.timestamp.isoformat(), episode.user_id, episode.utterance,
                 _action_to_json(action), action.obj if action else None,
                 episode.outcome.value if episode.outcome else None, episode.feedback),
            )
        return cur.lastrowid

    def recent(self, user_id: str | None = None, limit: int = 10) -> list[Interaction]:
        if user_id is None:
            rows = self.db.query("SELECT * FROM episodes ORDER BY id DESC LIMIT ?", (limit,))
        else:
            rows = self.db.query(
                "SELECT * FROM episodes WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                (user_id, limit))
        return [_row_to_interaction(r) for r in rows]

    def count(self, user_id: str | None = None, outcome: Outcome | None = None) -> int:
        sql, params = "SELECT COUNT(*) FROM episodes WHERE 1=1", []
        if user_id is not None:
            sql += " AND user_id = ?"
            params.append(user_id)
        if outcome is not None:
            sql += " AND outcome = ?"
            params.append(outcome.value)
        return self.db.query(sql, tuple(params))[0][0]

    def usual_object(self, user_id: str, category: str, world: WorldState,
                     min_count: int = 2) -> str | None:
        """Object of `category` this person most often received successfully.

        Returns None if there is no clear habit (fewer than `min_count` episodes, or a tie),
        so the caller asks instead of guessing.
        """
        rows = self.db.query(
            "SELECT obj FROM episodes WHERE user_id = ? AND outcome = ? AND obj IS NOT NULL",
            (user_id, Outcome.SUCCESS.value))
        counts = Counter(r["obj"] for r in rows
                         if r["obj"] in world.objects and world.objects[r["obj"]].category == category)
        ranked = counts.most_common(2)
        if not ranked or ranked[0][1] < min_count:
            return None
        if len(ranked) == 2 and ranked[0][1] == ranked[1][1]:
            return None
        return ranked[0][0]


def _action_to_json(action: Action | None) -> str | None:
    if action is None:
        return None
    data = asdict(action)
    data["type"] = action.type.value
    return json.dumps(data, sort_keys=True)


def _row_to_interaction(r) -> Interaction:
    action = None
    if r["action"]:
        data = json.loads(r["action"])
        data["type"] = ActionType(data["type"])
        action = Action(**data)
    return Interaction(
        user_id=r["user_id"],
        utterance=r["utterance"],
        timestamp=datetime.fromisoformat(r["timestamp"]),
        action=action,
        outcome=Outcome(r["outcome"]) if r["outcome"] else None,
        feedback=r["feedback"],
    )

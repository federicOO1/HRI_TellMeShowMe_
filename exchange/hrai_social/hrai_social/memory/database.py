"""SQLite storage shared by profiles, episodes and procedures.

One file holds the robot's whole long-term memory, so it survives restarts and can be
inspected (or deleted) by the family. Tests use an in-memory database.
"""
from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id                  TEXT PRIMARY KEY,
    name                     TEXT NOT NULL,
    age                      INTEGER NOT NULL,
    trust                    REAL NOT NULL,
    expertise                TEXT NOT NULL,
    verbosity                TEXT NOT NULL,
    preferences              TEXT NOT NULL,   -- JSON object
    forbidden_properties     TEXT NOT NULL,   -- JSON list
    protected_routine_owners TEXT NOT NULL    -- JSON list
);

CREATE TABLE IF NOT EXISTS trust_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp   TEXT NOT NULL,
    user_id     TEXT NOT NULL REFERENCES users(user_id),
    event       TEXT NOT NULL,
    delta       REAL NOT NULL,
    trust_after REAL NOT NULL,
    note        TEXT
);

CREATE TABLE IF NOT EXISTS episodes (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    user_id   TEXT NOT NULL,
    utterance TEXT NOT NULL,
    action    TEXT,            -- JSON of models.Action, or NULL
    obj       TEXT,            -- copy of action.obj, indexed for recall
    outcome   TEXT,
    feedback  TEXT
);
CREATE INDEX IF NOT EXISTS episodes_user_obj ON episodes(user_id, obj);

CREATE TABLE IF NOT EXISTS procedures (
    name          TEXT PRIMARY KEY,
    owner         TEXT NOT NULL,
    author        TEXT NOT NULL,
    steps         TEXT NOT NULL,  -- JSON list of steps
    aliases       TEXT NOT NULL,  -- JSON list of phrases that recall it
    allowed_users TEXT NOT NULL,  -- JSON list; empty = everyone
    created       TEXT NOT NULL,
    updated       TEXT NOT NULL
);
"""


class Database:
    def __init__(self, path: str | Path = ":memory:"):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self.conn:  # commits on success, rolls back on exception
            yield self.conn

    def query(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        return self.conn.execute(sql, params).fetchall()

    def close(self) -> None:
        self.conn.close()

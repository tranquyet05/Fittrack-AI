import json
import sqlite3
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
 id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS account_profiles (
 user_id INTEGER PRIMARY KEY REFERENCES users(id), payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS account_identity (
 user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
 full_name TEXT NOT NULL, avatar BLOB);
CREATE TABLE IF NOT EXISTS analyses (
 id TEXT PRIMARY KEY, created_at TEXT NOT NULL, payload TEXT NOT NULL,
 user_id INTEGER REFERENCES users(id));
CREATE TABLE IF NOT EXISTS plans (
 id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL,
 kind TEXT NOT NULL CHECK(kind IN ('workout','meal')), payload TEXT NOT NULL,
 user_id INTEGER REFERENCES users(id));
CREATE TABLE IF NOT EXISTS session_state (
 session_id TEXT PRIMARY KEY, pending TEXT, draft TEXT, updated_at TEXT NOT NULL,
 user_id INTEGER REFERENCES users(id));
CREATE TABLE IF NOT EXISTS plan_feedback (
 plan_id INTEGER NOT NULL REFERENCES plans(id) ON DELETE CASCADE,
 day INTEGER NOT NULL CHECK(day BETWEEN 0 AND 7),
 rating TEXT NOT NULL CHECK(rating IN ('easy','right','hard')),
 note TEXT NOT NULL,
 updated_at TEXT NOT NULL,
 PRIMARY KEY(plan_id, day));
"""


def now():
    return datetime.now(timezone.utc).isoformat()


class ClosingConnection(sqlite3.Connection):
    def __exit__(self, *args):
        try:
            return super().__exit__(*args)
        finally:
            self.close()


def connect(path):
    db = sqlite3.connect(path, factory=ClosingConnection)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def initialize(path):
    with connect(path) as db:
        db.executescript(SCHEMA)
        db.execute("BEGIN IMMEDIATE")
        for table in ("analyses", "plans", "session_state"):
            columns = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
            if "user_id" not in columns:
                db.execute(f"ALTER TABLE {table} ADD COLUMN user_id INTEGER REFERENCES users(id)")
        db.execute("CREATE INDEX IF NOT EXISTS analyses_by_user ON analyses(user_id, created_at)")
        db.execute("CREATE INDEX IF NOT EXISTS plans_by_user ON plans(user_id, id)")
        db.execute("CREATE INDEX IF NOT EXISTS plans_by_user_kind ON plans(user_id, kind, id)")


def unpack(rows):
    return [
        {key: row[key] for key in row.keys() if key not in ("user_id", "payload")}
        | {"payload": json.loads(row["payload"])}
        for row in rows
    ]

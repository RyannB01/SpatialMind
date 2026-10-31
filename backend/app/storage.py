"""Durable local project, version, task and simulation registry (SQLite/WAL)."""
from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4


class Store:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY, name TEXT NOT NULL, created REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, model_id TEXT NOT NULL, kind TEXT NOT NULL,
                    status TEXT NOT NULL, payload TEXT NOT NULL, updated REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS versions(id TEXT PRIMARY KEY, model_id TEXT NOT NULL, kind TEXT NOT NULL,
                    metadata TEXT NOT NULL, created REAL NOT NULL);
                CREATE INDEX IF NOT EXISTS versions_model ON versions(model_id,created);
                CREATE TABLE IF NOT EXISTS memberships(project_id TEXT, user_id TEXT, role TEXT,
                    PRIMARY KEY(project_id,user_id));
                CREATE TABLE IF NOT EXISTS models(id TEXT PRIMARY KEY, project_id TEXT NOT NULL, metadata TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, username TEXT UNIQUE NOT NULL,
                    salt TEXT NOT NULL, password_hash TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL, expires REAL NOT NULL);
            """)
            db.execute("INSERT OR IGNORE INTO projects VALUES ('local','Local scans',?)", (time.time(),))
            # A process restart cannot resume a running GPU/physics task automatically.
            db.execute("UPDATE tasks SET status='interrupted' WHERE status IN ('running','queued')")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA journal_mode=WAL")
        try:
            with db:
                yield db
        finally:
            db.close()

    def task(self, model_id: str, kind: str) -> str:
        task_id = str(uuid4())
        self.update_task(task_id, model_id, kind, "queued", {"progress": 0})
        return task_id

    def update_task(self, task_id, model_id, kind, status, payload):
        with self.connect() as db:
            db.execute("INSERT OR REPLACE INTO tasks VALUES (?,?,?,?,?,?)",
                       (task_id, model_id, kind, status, json.dumps(payload, allow_nan=False), time.time()))

    def get_task(self, task_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        if row is None:
            raise KeyError(task_id)
        return {**dict(row), "payload": json.loads(row["payload"])}

    def version(self, model_id, kind, metadata):
        version_id = str(uuid4())
        with self.connect() as db:
            db.execute("INSERT INTO versions VALUES (?,?,?,?,?)",
                       (version_id, model_id, kind, json.dumps(metadata, allow_nan=False), time.time()))
        return version_id

    def versions(self, model_id):
        with self.connect() as db:
            rows = db.execute("SELECT * FROM versions WHERE model_id=? ORDER BY created DESC", (model_id,)).fetchall()
        return [{**dict(r), "metadata": json.loads(r["metadata"])} for r in rows]


def write_json(path: Path, value):
    """Replace completed manifests atomically so readers never see partial JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False), encoding="utf-8")
    temporary.replace(path)

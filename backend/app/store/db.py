"""SQLite access: one connection shared by the whole process, guarded by a lock.

Every statement here is short, so callers (including async code) call it directly.
"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterable
from importlib import resources
from pathlib import Path


class Database:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.execute("PRAGMA busy_timeout=5000")
        self._migrate()

    def _migrate(self) -> None:
        with self._lock:
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations (name TEXT PRIMARY KEY)"
            )
            done = {r["name"] for r in self._conn.execute("SELECT name FROM schema_migrations")}
            files = sorted(
                (f for f in resources.files("app.store").joinpath("migrations").iterdir()
                 if f.name.endswith(".sql")),
                key=lambda f: f.name,
            )
            for f in files:
                if f.name in done:
                    continue
                self._conn.execute("BEGIN")
                try:
                    for statement in f.read_text(encoding="utf-8").split(";"):
                        if statement.strip():
                            self._conn.execute(statement)
                    self._conn.execute("INSERT INTO schema_migrations (name) VALUES (?)", (f.name,))
                    self._conn.execute("COMMIT")
                except BaseException:
                    self._conn.execute("ROLLBACK")
                    raise

    def execute(self, sql: str, params: Iterable = ()) -> int:
        """Run one statement and return the number of rows it changed."""
        with self._lock:
            return self._conn.execute(sql, tuple(params)).rowcount

    def query(self, sql: str, params: Iterable = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, tuple(params)).fetchall()

    def one(self, sql: str, params: Iterable = ()) -> sqlite3.Row | None:
        with self._lock:
            return self._conn.execute(sql, tuple(params)).fetchone()

    def transaction(self) -> _Transaction:
        return _Transaction(self)

    def ok(self) -> bool:
        try:
            return self.one("SELECT 1") is not None
        except sqlite3.Error:
            return False

    def close(self) -> None:
        with self._lock:
            self._conn.close()


class _Transaction:
    """`with db.transaction():` groups statements; rolls back if the block raises."""

    def __init__(self, db: Database):
        self._db = db

    def __enter__(self) -> Database:
        self._db._lock.acquire()
        self._db._conn.execute("BEGIN IMMEDIATE")
        return self._db

    def __exit__(self, exc_type, exc, tb) -> None:
        try:
            self._db._conn.execute("ROLLBACK" if exc_type else "COMMIT")
        finally:
            self._db._lock.release()

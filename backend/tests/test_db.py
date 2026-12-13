import sqlite3

import pytest

from app.store.db import Database


def test_fresh_folder_gets_schema(tmp_path):
    db = Database(tmp_path / "sub" / "app.db")
    tables = {r["name"] for r in db.query("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"tracks", "renders", "schema_migrations"} <= tables
    assert db.one("PRAGMA journal_mode")[0] == "wal"
    assert db.one("PRAGMA foreign_keys")[0] == 1
    assert db.ok()


def test_opening_twice_is_harmless(tmp_path):
    Database(tmp_path / "app.db").close()
    db = Database(tmp_path / "app.db")
    assert len(db.query("SELECT * FROM schema_migrations")) == 1


def _track(db, tid="a" * 32):
    db.execute(
        "INSERT INTO tracks (id, original_name, size_bytes, duration_sec, quality, status,"
        " created_at, updated_at) VALUES (?, 'x.mp3', 1, 1.0, 'standard', 'ready', 't', 't')",
        (tid,),
    )
    return tid


def test_render_key_range_is_enforced(tmp_path):
    db = Database(tmp_path / "app.db")
    tid = _track(db)
    for bad in (0, 37, -37):
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("INSERT INTO renders VALUES (?, ?, 'queued', NULL, 't')", (tid, bad))
    db.execute("INSERT INTO renders VALUES (?, ?, 'queued', NULL, 't')", (tid, -36))


def test_deleting_a_track_removes_its_renders(tmp_path):
    db = Database(tmp_path / "app.db")
    tid = _track(db)
    db.execute("INSERT INTO renders VALUES (?, 3, 'ready', NULL, 't')", (tid,))
    db.execute("DELETE FROM tracks WHERE id = ?", (tid,))
    assert db.query("SELECT * FROM renders") == []


def test_transaction_rolls_back_on_error(tmp_path):
    db = Database(tmp_path / "app.db")
    with pytest.raises(RuntimeError):
        with db.transaction():
            _track(db)
            raise RuntimeError("boom")
    assert db.query("SELECT * FROM tracks") == []

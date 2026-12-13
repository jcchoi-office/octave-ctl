"""Reads and writes for the tracks and renders tables."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.store.db import Database
from app.store.paths import check_key

Clock = Callable[[], datetime]

ACTIVE_TRACK = ("queued", "separating")
ACTIVE_RENDER = ("queued", "rendering")


def utcnow() -> datetime:
    return datetime.now(UTC)


def _iso(t: datetime) -> str:
    return t.astimezone(UTC).isoformat(timespec="milliseconds")


@dataclass(frozen=True)
class Track:
    id: str
    original_name: str
    size_bytes: int
    duration_sec: float
    quality: str
    status: str
    progress: float
    error: str | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class Render:
    track_id: str
    semitones: int
    status: str
    error: str | None
    created_at: datetime


def _track(row) -> Track:
    return Track(
        id=row["id"], original_name=row["original_name"], size_bytes=row["size_bytes"],
        duration_sec=row["duration_sec"], quality=row["quality"], status=row["status"],
        progress=row["progress"], error=row["error"],
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
    )


def _render(row) -> Render:
    return Render(
        track_id=row["track_id"], semitones=row["semitones"], status=row["status"],
        error=row["error"], created_at=datetime.fromisoformat(row["created_at"]),
    )


class Repo:
    def __init__(self, db: Database, clock: Clock = utcnow):
        self.db = db
        self.clock = clock

    def _now(self) -> str:
        return _iso(self.clock())

    # ---- tracks
    def add_track(self, track_id: str, name: str, size_bytes: int, duration_sec: float,
                  quality: str) -> Track:
        now = self._now()
        self.db.execute(
            "INSERT INTO tracks (id, original_name, size_bytes, duration_sec, quality, status,"
            " created_at, updated_at) VALUES (?, ?, ?, ?, ?, 'queued', ?, ?)",
            (track_id, name, size_bytes, duration_sec, quality, now, now),
        )
        return self.get_track(track_id)

    def get_track(self, track_id: str) -> Track | None:
        row = self.db.one("SELECT * FROM tracks WHERE id = ?", (track_id,))
        return _track(row) if row else None

    def list_tracks(self) -> list[Track]:
        return [_track(r) for r in self.db.query("SELECT * FROM tracks ORDER BY created_at DESC")]

    def track_ids(self) -> set[str]:
        return {r["id"] for r in self.db.query("SELECT id FROM tracks")}

    def set_track_status(self, track_id: str, status: str, *, error: str | None = None,
                         progress: float | None = None, only_if: tuple[str, ...] | None = None
                         ) -> bool:
        """Change a track's status. With only_if, do it only from one of those statuses."""
        sql = "UPDATE tracks SET status = ?, error = ?, updated_at = ?"
        params: list = [status, error, self._now()]
        if progress is not None:
            sql += ", progress = ?"
            params.append(progress)
        sql += " WHERE id = ?"
        params.append(track_id)
        if only_if:
            sql += f" AND status IN ({','.join('?' * len(only_if))})"
            params.extend(only_if)
        return self.db.execute(sql, params) == 1

    def set_track_progress(self, track_id: str, progress: float) -> None:
        self.db.execute(
            "UPDATE tracks SET progress = ?, updated_at = ? WHERE id = ? AND status = 'separating'",
            (max(0.0, min(1.0, progress)), self._now(), track_id),
        )

    def claim_next_queued_track(self) -> Track | None:
        """Take the oldest waiting track and mark it as being separated."""
        with self.db.transaction():
            row = self.db.one(
                "SELECT id FROM tracks WHERE status = 'queued' ORDER BY created_at, id LIMIT 1"
            )
            if row is None:
                return None
            self.set_track_status(row["id"], "separating", progress=0.0)
        return self.get_track(row["id"])

    def queue_positions(self) -> dict[str, int]:
        """1-based place in line for every waiting track."""
        rows = self.db.query(
            "SELECT id FROM tracks WHERE status = 'queued' ORDER BY created_at, id"
        )
        return {r["id"]: i for i, r in enumerate(rows, start=1)}

    def delete_track(self, track_id: str) -> bool:
        return self.db.execute("DELETE FROM tracks WHERE id = ?", (track_id,)) == 1

    def expired_track_ids(self, retention_days: int) -> list[str]:
        cutoff = _iso(self.clock() - timedelta(days=retention_days))
        rows = self.db.query("SELECT id FROM tracks WHERE created_at < ? ORDER BY created_at",
                             (cutoff,))
        return [r["id"] for r in rows]

    # ---- renders
    def get_render(self, track_id: str, semitones: int) -> Render | None:
        row = self.db.one("SELECT * FROM renders WHERE track_id = ? AND semitones = ?",
                          (track_id, check_key(semitones)))
        return _render(row) if row else None

    def list_renders(self, track_id: str | None = None) -> list[Render]:
        if track_id is None:
            rows = self.db.query("SELECT * FROM renders ORDER BY track_id, semitones")
        else:
            rows = self.db.query("SELECT * FROM renders WHERE track_id = ? ORDER BY semitones",
                                 (track_id,))
        return [_render(r) for r in rows]

    def add_render(self, track_id: str, semitones: int) -> Render:
        """Queue a key change. An earlier failed attempt for the same key is replaced."""
        n = check_key(semitones)
        self.db.execute(
            "INSERT INTO renders (track_id, semitones, status, error, created_at)"
            " VALUES (?, ?, 'queued', NULL, ?)"
            " ON CONFLICT (track_id, semitones) DO UPDATE SET status = 'queued', error = NULL,"
            " created_at = excluded.created_at",
            (track_id, n, self._now()),
        )
        return self.get_render(track_id, n)

    def set_render_status(self, track_id: str, semitones: int, status: str,
                          error: str | None = None) -> bool:
        return self.db.execute(
            "UPDATE renders SET status = ?, error = ? WHERE track_id = ? AND semitones = ?",
            (status, error, track_id, semitones),
        ) == 1

    def claim_next_queued_render(self) -> Render | None:
        with self.db.transaction():
            row = self.db.one(
                "SELECT track_id, semitones FROM renders WHERE status = 'queued'"
                " ORDER BY created_at LIMIT 1"
            )
            if row is None:
                return None
            self.set_render_status(row["track_id"], row["semitones"], "rendering")
        return self.get_render(row["track_id"], row["semitones"])

    def delete_render(self, track_id: str, semitones: int) -> bool:
        return self.db.execute("DELETE FROM renders WHERE track_id = ? AND semitones = ?",
                               (track_id, semitones)) == 1

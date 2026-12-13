"""How records look in API responses."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.context import Context
from app.store.repo import Render, Track


def _iso(t: datetime) -> str:
    return t.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def render_json(render: Render) -> dict:
    return {"semitones": render.semitones, "status": render.status, "error": render.error}


def track_json(ctx: Context, track: Track, renders: list[Render] | None = None,
               positions: dict[str, int] | None = None) -> dict:
    if renders is None:
        renders = ctx.repo.list_renders(track.id)
    if positions is None:
        positions = ctx.repo.queue_positions()
    return {
        "id": track.id,
        "name": track.original_name,
        "size_bytes": track.size_bytes,
        "duration_sec": round(track.duration_sec, 2),
        "quality": track.quality,
        "status": track.status,
        "progress": round(track.progress, 3),
        "error": track.error,
        "queue_position": positions.get(track.id),
        "created_at": _iso(track.created_at),
        "expires_at": _iso(track.created_at + timedelta(days=ctx.settings.retention_days)),
        "renders": [render_json(r) for r in renders],
    }

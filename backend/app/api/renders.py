"""Key change requests (PRD F3, F4)."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.api.serialize import render_json
from app.api.system import ctx_of
from app.api.tracks import load_track
from app.config import KEY_MAX, KEY_MIN
from app.errors import ApiError, not_found

router = APIRouter()

KEY_ZERO = {"semitones": 0, "status": "ready", "error": None}


def check_key_param(n: int) -> int:
    if not KEY_MIN <= n <= KEY_MAX:
        raise ApiError(422, "invalid_key", f"키는 {KEY_MIN}에서 +{KEY_MAX} 사이의 반음 수로 지정해 주세요.")
    return n


@router.put("/tracks/{track_id}/renders/{n}")
async def request_render(request: Request, track_id: str, n: int):
    ctx = ctx_of(request)
    check_key_param(n)
    track = load_track(ctx, track_id)
    if track.status != "ready":
        raise ApiError(409, "track_not_ready", "보컬 분리가 끝난 곡만 키를 바꿀 수 있습니다.")
    if n == 0:
        return KEY_ZERO  # the original key needs no conversion

    existing = ctx.repo.get_render(track_id, n)
    if existing is not None and existing.status == "ready":
        return render_json(existing)
    if existing is not None and existing.status in ("queued", "rendering"):
        return JSONResponse(render_json(existing), status_code=202)

    # Only the latest request for a track survives (PRD F3): anything else that is still
    # waiting or running for this track is stopped and forgotten.
    for other in ctx.repo.list_renders(track_id):
        if other.semitones == n or other.status not in ("queued", "rendering"):
            continue
        await ctx.rendering.cancel(track_id, other.semitones)
        current = ctx.repo.get_render(track_id, other.semitones)
        if current is not None and current.status in ("queued", "rendering"):  # it may have just finished
            ctx.repo.delete_render(track_id, other.semitones)

    render = ctx.repo.add_render(track_id, n)
    ctx.rendering.notify()
    return JSONResponse(render_json(render), status_code=202)


@router.get("/tracks/{track_id}/renders/{n}")
def render_status(request: Request, track_id: str, n: int):
    ctx = ctx_of(request)
    check_key_param(n)
    track = load_track(ctx, track_id)
    if n == 0:
        if track.status != "ready":
            raise not_found("변환 결과")
        return KEY_ZERO
    render = ctx.repo.get_render(track_id, n)
    if render is None:
        raise not_found("변환 결과")
    return render_json(render)

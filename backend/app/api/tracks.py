"""Upload, list, cancel and retry (PRD F1, F2)."""

from __future__ import annotations

import unicodedata
from collections import defaultdict

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.requests import ClientDisconnect

from app.api.serialize import track_json
from app.api.system import ctx_of
from app.audio.probe import NotAudio
from app.context import Context
from app.errors import ApiError, not_found
from app.jobs.cleanup import delete_track
from app.store.paths import is_track_id, new_track_id
from app.store.repo import Track

router = APIRouter()

# Keep this much disk free after an upload, so running jobs do not hit a full disk.
MIN_FREE_BYTES = 1024 * 1024 * 1024
MAX_NAME_CHARS = 200
QUALITIES = ("standard", "best")


def clean_name(raw: str | None) -> str:
    """The name shown in the list and used for downloads. Never used as a path."""
    name = unicodedata.normalize("NFC", raw or "")
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(ch for ch in name if ch.isprintable()).strip().strip(".")
    return name[:MAX_NAME_CHARS] or "노래"


def load_track(ctx: Context, track_id: str) -> Track:
    track = ctx.repo.get_track(track_id) if is_track_id(track_id) else None
    if track is None:
        raise not_found("곡")
    return track


def _too_big(ctx: Context) -> ApiError:
    return ApiError(413, "file_too_large",
                    f"파일이 너무 큽니다. {ctx.settings.max_upload_mb}MB 이하의 파일만 올릴 수 있습니다.")


@router.post("/tracks", status_code=201)
async def upload(request: Request, name: str | None = None, quality: str = "standard"):
    ctx = ctx_of(request)
    if quality not in QUALITIES:
        raise ApiError(422, "invalid_quality", "분리 품질은 기본 또는 최고 중에서 골라 주세요.")

    limit = ctx.settings.max_upload_bytes
    declared = request.headers.get("content-length", "")
    declared_bytes = int(declared) if declared.isdigit() else 0
    if declared_bytes > limit:
        raise _too_big(ctx)
    if ctx.paths.free_bytes() - declared_bytes < MIN_FREE_BYTES:
        raise ApiError(507, "disk_full", "서버 저장 공간이 부족합니다. 필요 없는 곡을 지운 뒤 다시 올려 주세요.")

    tmp = ctx.paths.new_tmp_file("upload")
    size = 0
    try:
        with open(tmp, "wb") as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > limit:
                    raise _too_big(ctx)
                f.write(chunk)
        if size == 0:
            raise ApiError(400, "empty_file", "빈 파일입니다. 노래 파일을 골라 주세요.")
        try:
            duration = await ctx.tools.probe_duration(tmp)
        except NotAudio:
            raise ApiError(
                400, "not_audio",
                "음원 파일로 읽을 수 없습니다. MP3, WAV, FLAC, M4A, OGG 파일을 올려 주세요.",
            ) from None
        if duration > ctx.settings.max_duration_sec:
            raise ApiError(413, "too_long",
                           f"곡이 너무 깁니다. {ctx.settings.max_duration_min}분 이하의 곡만 올릴 수 있습니다.")
        track_id = new_track_id()
        ctx.paths.publish(tmp, ctx.paths.source(track_id))
        try:
            track = ctx.repo.add_track(track_id, clean_name(name), size, duration, quality)
        except BaseException:
            ctx.paths.discard_track_dir(track_id)
            raise
    except ClientDisconnect:
        tmp.unlink(missing_ok=True)
        return JSONResponse({"code": "upload_aborted", "message": "올리기가 중단되었습니다."}, status_code=400)
    finally:
        tmp.unlink(missing_ok=True)

    ctx.separation.notify()
    return track_json(ctx, track)


@router.get("/tracks")
def list_tracks(request: Request):
    ctx = ctx_of(request)
    renders = defaultdict(list)
    for r in ctx.repo.list_renders():
        renders[r.track_id].append(r)
    positions = ctx.repo.queue_positions()
    return {"tracks": [track_json(ctx, t, renders[t.id], positions) for t in ctx.repo.list_tracks()]}


@router.get("/tracks/{track_id}")
def get_track(request: Request, track_id: str):
    ctx = ctx_of(request)
    return track_json(ctx, load_track(ctx, track_id))


@router.post("/tracks/{track_id}/cancel")
async def cancel(request: Request, track_id: str):
    ctx = ctx_of(request)
    track = load_track(ctx, track_id)
    if track.status not in ("queued", "separating"):
        raise ApiError(409, "not_cancelable", "대기 중이거나 분리 중인 곡만 취소할 수 있습니다.")
    await ctx.separation.cancel(track_id)
    ctx.repo.set_track_status(track_id, "canceled", progress=0.0, only_if=("queued", "separating"))
    return track_json(ctx, load_track(ctx, track_id))


@router.post("/tracks/{track_id}/retry")
def retry(request: Request, track_id: str):
    ctx = ctx_of(request)
    track = load_track(ctx, track_id)
    if track.status not in ("failed", "canceled"):
        raise ApiError(409, "not_retryable", "실패했거나 취소된 곡만 다시 시도할 수 있습니다.")
    if not ctx.paths.source(track_id).is_file():
        raise ApiError(409, "source_missing", "올린 파일이 남아 있지 않습니다. 곡을 지우고 다시 올려 주세요.")
    ctx.repo.set_track_status(track_id, "queued", progress=0.0, only_if=("failed", "canceled"))
    ctx.separation.notify()
    return track_json(ctx, load_track(ctx, track_id))


@router.delete("/tracks/{track_id}", status_code=204)
async def delete_one(request: Request, track_id: str):
    ctx = ctx_of(request)
    if not await delete_track(ctx, track_id):
        raise not_found("곡")
    return Response(status_code=204)


class DeleteMany(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=1000)


@router.post("/tracks/delete")
async def delete_many(request: Request, body: DeleteMany):
    """Delete the chosen tracks right away. One missing track does not stop the others."""
    ctx = ctx_of(request)
    results = []
    for track_id in dict.fromkeys(body.ids):  # each id once, in the order given
        results.append({"id": track_id, "deleted": await delete_track(ctx, track_id)})
    return {"results": results, "deleted": sum(r["deleted"] for r in results)}

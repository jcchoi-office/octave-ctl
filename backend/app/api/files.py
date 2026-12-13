"""Preview and download (PRD F3, F5). Both are served from the same conversion result."""

from __future__ import annotations

import asyncio
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse

from app.api.renders import check_key_param
from app.api.system import ctx_of
from app.api.tracks import load_track
from app.audio.convert import MEDIA_TYPE
from app.context import Context
from app.errors import ApiError, not_found
from app.store.paths import key_label

router = APIRouter()

_AUDIO_EXTENSIONS = {"mp3", "wav", "flac", "m4a", "aac", "ogg", "oga", "opus", "wma", "aiff", "aif", "mp4", "webm"}
_wav_locks: dict[tuple[str, int], asyncio.Lock] = {}


def download_name(original_name: str, semitones: int, fmt: str) -> str:
    """'노래.mp3' at +3 as flac -> '노래_MR_+3.flac' (PRD F5)."""
    stem = original_name
    if "." in stem and stem.rsplit(".", 1)[1].lower() in _AUDIO_EXTENSIONS:
        stem = stem.rsplit(".", 1)[0]
    stem = stem.strip() or "노래"
    key = f"_{key_label(semitones)}" if semitones else ""
    return f"{stem}_MR{key}.{fmt}"


def content_disposition(filename: str) -> str:
    """Attachment header that keeps Korean names intact (RFC 6266 / 5987)."""
    fallback = "".join(ch if ch.isascii() and ch.isprintable() and ch not in '"\\;' else "_" for ch in filename)
    return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(filename, safe='')}"


def _require_key(ctx: Context, track_id: str, n: int):
    """The track, if its MR at key n exists and is finished. Otherwise 404."""
    check_key_param(n)
    track = load_track(ctx, track_id)
    if track.status != "ready":
        raise not_found("음원")
    if n != 0:
        render = ctx.repo.get_render(track_id, n)
        if render is None or render.status != "ready":
            raise not_found("음원")
    return track


def _existing(path: Path) -> Path:
    if not path.is_file():
        raise not_found("음원")
    return path


@router.get("/tracks/{track_id}/audio/source/preview")
def source_preview(request: Request, track_id: str):
    ctx = ctx_of(request)
    track = load_track(ctx, track_id)
    if track.status != "ready":
        raise not_found("음원")
    return FileResponse(_existing(ctx.paths.source_mp3(track_id)), media_type=MEDIA_TYPE["mp3"])


@router.get("/tracks/{track_id}/audio/{n}/preview")
def preview(request: Request, track_id: str, n: int):
    ctx = ctx_of(request)
    _require_key(ctx, track_id, n)
    return FileResponse(_existing(ctx.paths.audio(track_id, n, "mp3")), media_type=MEDIA_TYPE["mp3"])


@router.get("/tracks/{track_id}/audio/{n}/download")
async def download(request: Request, track_id: str, n: int, format: str = "mp3"):
    ctx = ctx_of(request)
    if format not in MEDIA_TYPE:
        raise ApiError(422, "invalid_format", "형식은 mp3, wav, flac 중에서 골라 주세요.")
    track = _require_key(ctx, track_id, n)
    path = ctx.paths.audio(track_id, n, format)
    if format == "wav" and not path.is_file():
        await _make_wav(ctx, track_id, n, path)
    return FileResponse(
        _existing(path), media_type=MEDIA_TYPE[format],
        headers={"Content-Disposition": content_disposition(download_name(track.original_name, n, format))},
    )


async def _make_wav(ctx: Context, track_id: str, n: int, path: Path) -> None:
    """WAV is made the first time it is asked for, from the lossless result, then kept."""
    lock = _wav_locks.setdefault((track_id, n), asyncio.Lock())
    try:
        async with lock:
            if path.is_file():
                return
            tmp = ctx.paths.new_tmp_file("wav")
            try:
                await ctx.tools.encode(_existing(ctx.paths.audio(track_id, n, "flac")), tmp, "wav")
                # The track may have been deleted while we were encoding: do not bring its folder back.
                if ctx.repo.get_track(track_id) is None:
                    raise not_found("음원")
                ctx.paths.publish(tmp, path)
            finally:
                tmp.unlink(missing_ok=True)
    finally:
        if not lock.locked():
            _wav_locks.pop((track_id, n), None)

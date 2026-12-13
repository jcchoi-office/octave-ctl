"""Health check and the settings the screen needs."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.config import KEY_MAX, KEY_MIN
from app.context import Context

health_router = APIRouter()
router = APIRouter()


def ctx_of(request: Request) -> Context:
    return request.app.state.ctx


def _can_write(ctx: Context) -> bool:
    probe = ctx.paths.tmp / ".healthz"
    try:
        ctx.paths.tmp.mkdir(parents=True, exist_ok=True)
        probe.write_bytes(b"ok")
        probe.unlink()
        return True
    except OSError:
        return False


@health_router.get("/healthz")
def healthz(request: Request):
    ctx = ctx_of(request)
    checks = {"database": ctx.db.ok(), "storage": _can_write(ctx)}
    ok = all(checks.values())
    return JSONResponse({"status": "ok" if ok else "unavailable", **checks},
                        status_code=200 if ok else 503)


@router.get("/config")
def config(request: Request):
    s = ctx_of(request).settings
    return {
        "max_upload_mb": s.max_upload_mb,
        "max_duration_min": s.max_duration_min,
        "retention_days": s.retention_days,
        "key_min": KEY_MIN,
        "key_max": KEY_MAX,
        "formats": ["mp3", "wav", "flac"],
        "qualities": ["standard", "best"],
    }

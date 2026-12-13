"""Application factory. Run with: uvicorn app.main:create_app --factory --workers 1

Exactly one server process: the job workers live inside it (ARCH section 2).
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import APIRouter, FastAPI
from fastapi.staticfiles import StaticFiles

from app import errors
from app.api import files, renders, system, tracks
from app.audio.tools import AudioTools
from app.config import Settings
from app.context import Context
from app.jobs.cleanup import Cleaner
from app.jobs.rendering import RenderWorker
from app.jobs.separation import SeparationWorker
from app.store.db import Database
from app.store.paths import Paths
from app.store.recovery import recover
from app.store.repo import Clock, Repo, utcnow


def create_app(settings: Settings | None = None, tools: Any = None,
               clock: Clock = utcnow) -> FastAPI:
    settings = settings or Settings.from_env()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        paths = Paths(settings.data_dir)
        paths.ensure()
        db = Database(paths.db)
        repo = Repo(db, clock)
        ctx = Context(settings=settings, paths=paths, db=db, repo=repo, clock=clock,
                      tools=tools or AudioTools(settings.torch_threads))
        recover(paths, repo)
        ctx.separation = SeparationWorker(ctx)
        ctx.rendering = RenderWorker(ctx)
        app.state.ctx = ctx
        ctx.separation.start()
        ctx.rendering.start()
        cleaner = ctx.extras["cleaner"] = Cleaner(ctx)
        cleaner.start()
        try:
            yield
        finally:
            # Stops running jobs and kills their child processes before the server exits.
            await cleaner.stop()
            await ctx.separation.stop()
            await ctx.rendering.stop()
            db.close()

    app = FastAPI(title="octave-ctl", lifespan=lifespan, docs_url="/api/docs",
                  openapi_url="/api/openapi.json", redoc_url=None)
    errors.install(app)

    api = APIRouter(prefix="/api/v1")
    api.include_router(system.router)
    api.include_router(tracks.router)
    api.include_router(renders.router)
    api.include_router(files.router)
    app.include_router(system.health_router)
    app.include_router(api)

    # The built screen is served by the same process. Mounted last, so /api and /healthz win.
    if settings.static_dir is not None and settings.static_dir.is_dir():
        app.mount("/", StaticFiles(directory=settings.static_dir, html=True), name="screen")
    return app

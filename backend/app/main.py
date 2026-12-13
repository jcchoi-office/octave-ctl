"""Application factory. Run with: uvicorn app.main:create_app --factory --workers 1

Exactly one server process: the job workers live inside it (ARCH section 2).
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import APIRouter, FastAPI

from app import errors
from app.api import system
from app.config import Settings
from app.context import Context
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
        ctx = Context(settings=settings, paths=paths, db=db, repo=repo, clock=clock, tools=tools)
        recover(paths, repo)
        app.state.ctx = ctx
        try:
            yield
        finally:
            db.close()

    app = FastAPI(title="octave-ctl", lifespan=lifespan, docs_url="/api/docs",
                  openapi_url="/api/openapi.json", redoc_url=None)
    errors.install(app)

    api = APIRouter(prefix="/api/v1")
    api.include_router(system.router)
    app.include_router(system.health_router)
    app.include_router(api)
    return app

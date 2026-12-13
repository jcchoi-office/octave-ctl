"""Deleting tracks: by hand, and automatically after the retention period (PRD F6).

Both ways go through delete_track, so they remove exactly the same things.
"""

from __future__ import annotations

import asyncio
import logging

from app.context import Context
from app.store.paths import is_track_id

log = logging.getLogger(__name__)

CLEAN_EVERY_SECONDS = 3600


async def delete_track(ctx: Context, track_id: str) -> bool:
    """Remove a track and everything made from it. Returns False if there was no such track.

    Order matters (ARCH 3.4): stop its jobs, forget the record, then remove the folder.
    If the server dies in between, startup recovery removes what is left.
    """
    if not is_track_id(track_id) or ctx.repo.get_track(track_id) is None:
        return False
    await ctx.separation.cancel(track_id)
    await ctx.rendering.cancel(track_id)
    existed = ctx.repo.delete_track(track_id)
    ctx.paths.discard_track_dir(track_id)
    if existed:
        log.info("track deleted: track=%s", track_id)
    return existed


class Cleaner:
    """Deletes tracks older than RETENTION_DAYS: once at startup, then every hour."""

    def __init__(self, ctx: Context):
        self.ctx = ctx
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        self._task = asyncio.create_task(self._loop(), name="cleaner")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None

    async def run_once(self) -> list[str]:
        removed = []
        for track_id in self.ctx.repo.expired_track_ids(self.ctx.settings.retention_days):
            if await delete_track(self.ctx, track_id):
                removed.append(track_id)
        if removed:
            log.info("retention cleanup removed %d track(s)", len(removed))
        return removed

    async def _loop(self) -> None:
        while True:
            try:
                await self.run_once()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("retention cleanup failed; will try again later")
            await asyncio.sleep(CLEAN_EVERY_SECONDS)

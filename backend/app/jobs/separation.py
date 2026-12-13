"""The separation worker: takes waiting tracks oldest first, one at a time (PRD F2)."""

from __future__ import annotations

import asyncio
import logging
import shutil

from app.audio.runner import ToolError
from app.context import Context
from app.store.repo import Track

log = logging.getLogger(__name__)

SEPARATION_FAILED = "보컬 분리에 실패했습니다. 다시 시도해 주세요."
# Separation fills the bar up to here; the rest is writing the result files.
SEPARATION_SHARE = 0.92


class SeparationWorker:
    def __init__(self, ctx: Context):
        self.ctx = ctx
        self._wake = asyncio.Event()
        self._loop_task: asyncio.Task | None = None
        self._current_id: str | None = None
        self._current_task: asyncio.Task | None = None

    def start(self) -> None:
        self._loop_task = asyncio.create_task(self._loop(), name="separation-worker")

    async def stop(self) -> None:
        """Stop the worker and whatever it is running. The track stays 'separating' and is
        turned into 'failed, retry possible' by the recovery step at the next start."""
        if self._loop_task is not None:
            self._loop_task.cancel()
            await asyncio.gather(self._loop_task, return_exceptions=True)
            self._loop_task = None

    def notify(self) -> None:
        self._wake.set()

    @property
    def current_track_id(self) -> str | None:
        return self._current_id

    async def cancel(self, track_id: str) -> bool:
        """Stop the running job if it is for this track, and wait until its process is gone."""
        if self._current_id != track_id or self._current_task is None:
            return False
        task = self._current_task
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        return True

    async def _loop(self) -> None:
        while True:
            self._wake.clear()
            track = self.ctx.repo.claim_next_queued_track()
            if track is None:
                await self._wake.wait()
                continue
            self._current_id = track.id
            self._current_task = asyncio.create_task(self._run(track), name=f"separate-{track.id}")
            try:
                await asyncio.wait([self._current_task])
            except asyncio.CancelledError:
                self._current_task.cancel()
                await asyncio.gather(self._current_task, return_exceptions=True)
                raise
            finally:
                self._current_id = None
                self._current_task = None

    async def _run(self, track: Track) -> None:
        ctx = self.ctx
        paths, repo, tools = ctx.paths, ctx.repo, ctx.tools
        work = paths.new_tmp_dir("sep")
        last = -1.0

        def on_progress(fraction: float) -> None:
            nonlocal last
            value = fraction * SEPARATION_SHARE
            if value - last >= 0.01:
                last = value
                repo.set_track_progress(track.id, value)

        try:
            log.info("separation started: track=%s quality=%s", track.id, track.quality)
            wav = await tools.separate(paths.source(track.id), track.quality, work / "demucs", on_progress)
            flac, mr_mp3, source_mp3 = work / "mr.flac", work / "mr.mp3", work / "source.mp3"
            await tools.encode(wav, flac, "flac")
            repo.set_track_progress(track.id, 0.95)
            await tools.encode(flac, mr_mp3, "mp3")
            repo.set_track_progress(track.id, 0.98)
            await tools.encode(paths.source(track.id), source_mp3, "mp3")
            # Files first, then the record: a record that says "ready" always has its files.
            paths.publish(flac, paths.audio(track.id, 0, "flac"))
            paths.publish(mr_mp3, paths.audio(track.id, 0, "mp3"))
            paths.publish(source_mp3, paths.source_mp3(track.id))
            repo.set_track_status(track.id, "ready", progress=1.0, only_if=("separating",))
            log.info("separation finished: track=%s", track.id)
        except asyncio.CancelledError:
            log.info("separation stopped: track=%s", track.id)
            raise
        except Exception as e:
            detail = e.tail if isinstance(e, ToolError) else repr(e)
            log.error("separation failed: track=%s\n%s", track.id, detail)
            repo.set_track_status(track.id, "failed", error=SEPARATION_FAILED, progress=0.0,
                                  only_if=("separating",))
        finally:
            shutil.rmtree(work, ignore_errors=True)

"""The key-change worker: one request at a time, always starting from the key-0 MR."""

from __future__ import annotations

import asyncio
import logging
import shutil

from app.audio.runner import ToolError
from app.context import Context
from app.store.repo import Render

log = logging.getLogger(__name__)

RENDER_FAILED = "키 변환에 실패했습니다. 다시 시도해 주세요."


class RenderWorker:
    def __init__(self, ctx: Context):
        self.ctx = ctx
        self._wake = asyncio.Event()
        self._loop_task: asyncio.Task | None = None
        self._current: tuple[str, int] | None = None
        self._current_task: asyncio.Task | None = None

    def start(self) -> None:
        self._loop_task = asyncio.create_task(self._loop(), name="render-worker")

    async def stop(self) -> None:
        if self._loop_task is not None:
            self._loop_task.cancel()
            await asyncio.gather(self._loop_task, return_exceptions=True)
            self._loop_task = None

    def notify(self) -> None:
        self._wake.set()

    async def cancel(self, track_id: str, semitones: int | None = None) -> bool:
        """Stop the running key change if it is for this track (and this key, if given)."""
        if self._current is None or self._current_task is None:
            return False
        if self._current[0] != track_id or (semitones is not None and self._current[1] != semitones):
            return False
        task = self._current_task
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        return True

    async def _loop(self) -> None:
        while True:
            self._wake.clear()
            render = self.ctx.repo.claim_next_queued_render()
            if render is None:
                await self._wake.wait()
                continue
            self._current = (render.track_id, render.semitones)
            self._current_task = asyncio.create_task(
                self._run(render), name=f"render-{render.track_id}-{render.semitones}"
            )
            try:
                await asyncio.wait([self._current_task])
            except asyncio.CancelledError:
                self._current_task.cancel()
                await asyncio.gather(self._current_task, return_exceptions=True)
                raise
            finally:
                self._current = None
                self._current_task = None

    async def _run(self, render: Render) -> None:
        paths, repo, tools = self.ctx.paths, self.ctx.repo, self.ctx.tools
        tid, n = render.track_id, render.semitones
        work = paths.new_tmp_dir("render")
        try:
            log.info("key change started: track=%s key=%+d", tid, n)
            wav, flac, mp3 = work / "out.wav", work / "out.flac", work / "out.mp3"
            # Always from the key-0 original, never from another shifted result (AGENTS rule 2).
            await tools.shift(paths.audio(tid, 0, "flac"), wav, n)
            await tools.encode(wav, flac, "flac")
            await tools.encode(flac, mp3, "mp3")
            paths.publish(flac, paths.audio(tid, n, "flac"))
            paths.publish(mp3, paths.audio(tid, n, "mp3"))
            repo.set_render_status(tid, n, "ready")
            log.info("key change finished: track=%s key=%+d", tid, n)
        except asyncio.CancelledError:
            log.info("key change stopped: track=%s key=%+d", tid, n)
            raise
        except Exception as e:
            detail = e.tail if isinstance(e, ToolError) else repr(e)
            log.error("key change failed: track=%s key=%+d\n%s", tid, n, detail)
            repo.set_render_status(tid, n, "failed", RENDER_FAILED)
        finally:
            shutil.rmtree(work, ignore_errors=True)

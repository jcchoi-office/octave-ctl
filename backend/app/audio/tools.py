"""The audio operations the rest of the app uses. Tests swap this for a fake."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from app.audio import convert, pitch, probe, separate


class AudioTools:
    def __init__(self, torch_threads: int = 0):
        self.torch_threads = torch_threads

    async def probe_duration(self, path: Path) -> float:
        return await probe.probe_duration(path)

    async def separate(self, source: Path, quality: str, workdir: Path,
                       on_progress: Callable[[float], None] | None = None) -> Path:
        return await separate.separate(source, quality, workdir, on_progress, self.torch_threads)

    async def shift(self, src: Path, dst_wav: Path, semitones: int) -> None:
        await pitch.shift(src, dst_wav, semitones)

    async def encode(self, src: Path, dst: Path, fmt: str) -> None:
        await convert.encode(src, dst, fmt)

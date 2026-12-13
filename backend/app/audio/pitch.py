"""Key change with Rubber Band: pitch moves by whole semitones, tempo and length stay."""

from __future__ import annotations

from pathlib import Path

from app.audio.runner import run
from app.store.paths import check_key


async def shift(src: Path, dst_wav: Path, semitones: int) -> None:
    """Shift src by semitones into a WAV file. -3 selects the R3 (finer) engine."""
    n = check_key(semitones)
    if n == 0:
        raise ValueError("key 0 is the original; there is nothing to shift")
    await run(["rubberband", "-q", "-3", "-p", str(n), str(src), str(dst_wav)])

"""Vocal removal with Demucs, run as a child process (ARCH section 2 and 8)."""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Callable
from pathlib import Path

from app.audio.runner import run

MODELS = {"standard": "htdemucs", "best": "htdemucs_ft"}
# htdemucs_ft is four models run one after another, each with its own progress bar.
PASSES = {"standard": 1, "best": 4}

_BAR = re.compile(r"(\d+(?:\.\d+)?)/(\d+(?:\.\d+)?)\s*\[")


class ProgressParser:
    """Turns Demucs progress-bar lines into one overall fraction from 0 to 1."""

    def __init__(self, passes: int):
        self.passes = max(1, passes)
        self._pass = 0
        self._last = 0.0
        self.fraction = 0.0

    def feed(self, line: str) -> float | None:
        m = _BAR.search(line)
        if not m:
            return None
        done, total = float(m.group(1)), float(m.group(2))
        if total <= 0:
            return None
        current = min(1.0, done / total)
        if current < self._last - 0.5 and self._pass < self.passes - 1:
            self._pass += 1  # the bar started over: next model
        self._last = current
        fraction = (self._pass + current) / self.passes
        self.fraction = max(self.fraction, min(1.0, fraction))  # never goes backwards
        return self.fraction


async def separate(source: Path, quality: str, workdir: Path,
                   on_progress: Callable[[float], None] | None = None, threads: int = 0) -> Path:
    """Split source into vocals and the rest. Returns the path of the instrumental WAV."""
    model = MODELS[quality]
    parser = ProgressParser(PASSES[quality])

    def on_line(line: str) -> None:
        fraction = parser.feed(line)
        if fraction is not None and on_progress is not None:
            on_progress(fraction)

    env = None
    if threads > 0:
        env = dict(os.environ)
        for name in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
            env[name] = str(threads)

    await run(
        [sys.executable, "-m", "demucs", "-n", model, "--two-stems", "vocals", "-d", "cpu",
         "-o", str(workdir), "--filename", "{stem}.{ext}", str(source)],
        on_line=on_line, env=env,
    )
    result = workdir / model / "no_vocals.wav"
    if not result.is_file():
        raise FileNotFoundError("separation finished without an instrumental track")
    return result

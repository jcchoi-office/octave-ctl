"""A stand-in for the real audio tools: instant, no ffmpeg or model needed."""

from __future__ import annotations

import asyncio
import threading
from pathlib import Path

from app.audio.probe import NotAudio


class FakeTools:
    def __init__(self):
        self.durations: dict[bytes, float] = {}
        self.default_duration = 30.0
        self.fail_separation = False
        self.fail_shift = False
        # Tests run in another thread than the server, so these are threading events.
        self.hold_separation: threading.Event | None = None  # set() to let separation finish
        self.hold_shift: threading.Event | None = None
        self.calls: list[tuple] = []
        self.active = 0
        self.max_active = 0
        self.shift_active = 0
        self.max_shift_active = 0

    async def probe_duration(self, path: Path) -> float:
        data = Path(path).read_bytes()
        if data.startswith(b"NOTAUDIO"):
            raise NotAudio("fake")
        return self.durations.get(data[:8], self.default_duration)

    async def separate(self, source, quality, workdir, on_progress=None) -> Path:
        self.calls.append(("separate", Path(source).parent.name, quality))
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            if on_progress:
                on_progress(0.5)
            while self.hold_separation is not None and not self.hold_separation.is_set():
                await asyncio.sleep(0.005)
            await asyncio.sleep(0)
            if self.fail_separation:
                raise RuntimeError("fake separation failure")
            out = Path(workdir) / "no_vocals.wav"
            out.parent.mkdir(parents=True, exist_ok=True)
            (Path(workdir) / "vocals.wav").write_bytes(b"VOCALS")
            out.write_bytes(b"MR:" + Path(source).read_bytes())
            if on_progress:
                on_progress(1.0)
            return out
        finally:
            self.active -= 1

    async def shift(self, src, dst_wav, semitones) -> None:
        self.calls.append(("shift", Path(src).name, semitones))
        self.shift_active += 1
        self.max_shift_active = max(self.max_shift_active, self.shift_active)
        try:
            while self.hold_shift is not None and not self.hold_shift.is_set():
                await asyncio.sleep(0.005)
            await asyncio.sleep(0)
            if self.fail_shift:
                raise RuntimeError("fake shift failure")
            Path(dst_wav).write_bytes(f"SHIFT{semitones:+d}:".encode() + Path(src).read_bytes())
        finally:
            self.shift_active -= 1

    async def encode(self, src, dst, fmt) -> None:
        self.calls.append(("encode", Path(src).name, fmt))
        Path(dst).write_bytes(fmt.encode() + b"|" + Path(src).read_bytes())

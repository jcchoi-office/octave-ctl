"""Decide whether an uploaded file is audio, by reading its content (never its name)."""

from __future__ import annotations

import json
from pathlib import Path

from app.audio.runner import ToolError, run


class NotAudio(Exception):
    """The file has no audio the tools can read."""


async def probe_duration(path: Path) -> float:
    """Length of the first audio stream in seconds. Raises NotAudio if there is none."""
    try:
        out = await run(
            ["ffprobe", "-v", "error", "-select_streams", "a:0",
             "-show_entries", "stream=codec_type,duration:format=duration", "-of", "json", str(path)],
            capture_stdout=True,
        )
    except ToolError as e:
        raise NotAudio("unreadable") from e
    try:
        info = json.loads(out)
    except json.JSONDecodeError as e:
        raise NotAudio("unreadable") from e
    streams = [s for s in info.get("streams", []) if s.get("codec_type") == "audio"]
    if not streams:
        raise NotAudio("no audio stream")
    for raw in (info.get("format", {}).get("duration"), streams[0].get("duration")):
        try:
            seconds = float(raw)
        except (TypeError, ValueError):
            continue
        if seconds > 0:
            return seconds
    raise NotAudio("unknown length")

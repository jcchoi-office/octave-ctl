"""Format conversion with FFmpeg. Everything is 44.1 kHz, stereo, 16 bit (ARCH 5.2)."""

from __future__ import annotations

from pathlib import Path

from app.audio.runner import run

SAMPLE_RATE = 44100

_CODEC = {
    "flac": ["-c:a", "flac", "-sample_fmt", "s16", "-f", "flac"],
    "mp3": ["-c:a", "libmp3lame", "-b:a", "320k", "-f", "mp3"],
    "wav": ["-c:a", "pcm_s16le", "-f", "wav"],
}

MEDIA_TYPE = {"flac": "audio/flac", "mp3": "audio/mpeg", "wav": "audio/wav"}


async def encode(src: Path, dst: Path, fmt: str) -> None:
    """Write the first audio stream of src to dst in the given format."""
    if fmt not in _CODEC:
        raise ValueError(f"unknown format {fmt!r}")
    await run([
        "ffmpeg", "-v", "error", "-nostdin", "-y", "-i", str(src),
        "-map", "0:a:0", "-vn", "-map_metadata", "-1",
        "-ac", "2", "-ar", str(SAMPLE_RATE), *_CODEC[fmt], str(dst),
    ])

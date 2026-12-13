"""Where files live under DATA_DIR (ARCH 5.2). The only place that builds paths.

Nothing a user typed ever becomes part of a path: track ids are checked against
a strict pattern and keys must be whole numbers in range.
"""

from __future__ import annotations

import os
import re
import shutil
import uuid
from pathlib import Path

from app.config import KEY_MAX, KEY_MIN

_TRACK_ID = re.compile(r"^[0-9a-f]{32}$")


class InvalidTrackId(ValueError):
    pass


class InvalidKey(ValueError):
    pass


def new_track_id() -> str:
    return uuid.uuid4().hex


def is_track_id(value: object) -> bool:
    return isinstance(value, str) and _TRACK_ID.match(value) is not None


def check_key(semitones: object) -> int:
    """Return the key as an int, or raise if it is not a whole number in -36..36."""
    if isinstance(semitones, bool) or not isinstance(semitones, int):
        raise InvalidKey(f"key must be a whole number, got {semitones!r}")
    if not KEY_MIN <= semitones <= KEY_MAX:
        raise InvalidKey(f"key must be between {KEY_MIN} and {KEY_MAX}, got {semitones}")
    return semitones


def key_label(semitones: int) -> str:
    """'+3', '-12', '0': used in file names on disk and in download names."""
    n = check_key(semitones)
    return f"{n:+d}" if n else "0"


class Paths:
    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.db = self.data_dir / "app.db"
        self.tracks = self.data_dir / "tracks"
        self.tmp = self.data_dir / "tmp"

    def ensure(self) -> None:
        self.tracks.mkdir(parents=True, exist_ok=True)
        self.tmp.mkdir(parents=True, exist_ok=True)

    # ---- one folder per track
    def track_dir(self, track_id: str) -> Path:
        if not is_track_id(track_id):
            raise InvalidTrackId(repr(track_id))
        return self.tracks / track_id

    def source(self, track_id: str) -> Path:
        return self.track_dir(track_id) / "source"

    def source_mp3(self, track_id: str) -> Path:
        return self.track_dir(track_id) / "source.mp3"

    def audio(self, track_id: str, semitones: int, fmt: str) -> Path:
        """The MR at a key in a format. Key 0 is the separation result itself."""
        n = check_key(semitones)
        d = self.track_dir(track_id)
        if fmt == "wav":
            return d / "exports" / f"{key_label(n)}.wav"
        if fmt not in ("flac", "mp3"):
            raise ValueError(f"unknown format {fmt!r}")
        if n == 0:
            return d / f"mr.{fmt}"
        return d / "renders" / f"{key_label(n)}.{fmt}"

    # ---- temporary work
    def new_tmp_dir(self, prefix: str) -> Path:
        d = self.tmp / f"{prefix}-{uuid.uuid4().hex}"
        d.mkdir(parents=True)
        return d

    def new_tmp_file(self, prefix: str) -> Path:
        self.tmp.mkdir(parents=True, exist_ok=True)
        return self.tmp / f"{prefix}-{uuid.uuid4().hex}"

    @staticmethod
    def publish(tmp_path: Path, final_path: Path) -> None:
        """Move a finished file into place in one step, so a half-written file is never visible."""
        final_path.parent.mkdir(parents=True, exist_ok=True)
        os.replace(tmp_path, final_path)

    def discard_track_dir(self, track_id: str) -> None:
        """Remove a track folder: rename it out of the way first, then delete."""
        d = self.track_dir(track_id)
        if not d.exists():
            return
        trash = self.tmp / f"trash-{track_id}-{uuid.uuid4().hex[:8]}"
        self.tmp.mkdir(parents=True, exist_ok=True)
        os.replace(d, trash)
        shutil.rmtree(trash, ignore_errors=True)

    def free_bytes(self) -> int:
        return shutil.disk_usage(self.data_dir).free

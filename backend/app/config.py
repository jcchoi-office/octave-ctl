"""Settings read from environment variables (PRD section 6)."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

KEY_MIN = -36
KEY_MAX = 36


class ConfigError(ValueError):
    """A setting has a value the service cannot run with."""


def _int(env: Mapping[str, str], name: str, default: int, minimum: int) -> int:
    raw = env.get(name, "").strip()
    if raw == "":
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ConfigError(f"{name} must be a whole number, got {raw!r}") from None
    if value < minimum:
        raise ConfigError(f"{name} must be {minimum} or more, got {value}")
    return value


@dataclass(frozen=True)
class Settings:
    port: int = 8000
    data_dir: Path = Path("/data")
    retention_days: int = 7
    max_upload_mb: int = 200
    max_duration_min: int = 20
    torch_threads: int = 0
    static_dir: Path | None = None

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def max_duration_sec(self) -> int:
        return self.max_duration_min * 60

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        env = os.environ if env is None else env
        data_dir = env.get("DATA_DIR", "").strip() or "/data"
        static_dir = env.get("STATIC_DIR", "").strip()
        return cls(
            port=_int(env, "PORT", 8000, 1),
            data_dir=Path(data_dir),
            retention_days=_int(env, "RETENTION_DAYS", 7, 1),
            max_upload_mb=_int(env, "MAX_UPLOAD_MB", 200, 1),
            max_duration_min=_int(env, "MAX_DURATION_MIN", 20, 1),
            torch_threads=_int(env, "TORCH_THREADS", 0, 0),
            static_dir=Path(static_dir) if static_dir else None,
        )

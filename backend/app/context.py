"""Everything a request handler or worker needs, built once at startup."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.config import Settings
from app.store.db import Database
from app.store.paths import Paths
from app.store.repo import Clock, Repo


@dataclass
class Context:
    settings: Settings
    paths: Paths
    db: Database
    repo: Repo
    clock: Clock
    tools: Any = None
    separation: Any = None
    rendering: Any = None
    extras: dict = field(default_factory=dict)

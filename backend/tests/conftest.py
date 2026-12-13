import shutil
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.store.db import Database
from app.store.paths import Paths
from app.store.repo import Repo

HAVE_TOOLS = all(shutil.which(t) for t in ("ffmpeg", "ffprobe", "rubberband"))


def pytest_collection_modifyitems(config, items):
    """Tests that need the real audio tools only run where they are installed (the container)."""
    if HAVE_TOOLS:
        return
    skip = pytest.mark.skip(reason="ffmpeg / rubberband not installed here; run in the container")
    for item in items:
        if "tools" in item.keywords:
            item.add_marker(skip)


class FakeClock:
    def __init__(self):
        self.now = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)

    def __call__(self):
        self.now += timedelta(milliseconds=1)  # every call is later than the one before
        return self.now

    def advance(self, **kw):
        self.now += timedelta(**kw)


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def paths(tmp_path):
    p = Paths(tmp_path / "data")
    p.ensure()
    return p


@pytest.fixture
def repo(paths, clock):
    db = Database(paths.db)
    yield Repo(db, clock)
    db.close()


@pytest.fixture
def settings(tmp_path):
    return Settings(data_dir=tmp_path / "data", max_upload_mb=1, max_duration_min=1)


@pytest.fixture
def client(settings, clock):
    with TestClient(create_app(settings, clock=clock)) as c:
        yield c

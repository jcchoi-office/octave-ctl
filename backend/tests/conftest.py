import shutil
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.store.db import Database
from app.store.paths import Paths
from app.store.repo import Repo
from tests.fakes import FakeTools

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
def tools():
    return FakeTools()


@pytest.fixture
def client(settings, clock, tools):
    with TestClient(create_app(settings, tools=tools, clock=clock)) as c:
        yield c


def wait_for(check, timeout=5.0):
    """Poll until check() returns something truthy; fail the test if it never does."""
    import time

    deadline = time.monotonic() + timeout
    while True:
        value = check()
        if value:
            return value
        if time.monotonic() > deadline:
            raise AssertionError("timed out waiting for a condition")
        time.sleep(0.01)


def upload(client, data=b"AUDIO001", name="노래.mp3", quality="standard"):
    return client.post("/api/v1/tracks", params={"name": name, "quality": quality}, content=data)


def wait_status(client, track_id, status, timeout=5.0):
    return wait_for(lambda: (t := client.get(f"/api/v1/tracks/{track_id}").json())["status"] == status and t,
                    timeout)


def ready_track(client, data=b"AUDIO001", name="노래.mp3"):
    """Upload a track and wait until its separation is done. Returns its id."""
    track_id = upload(client, data, name).json()["id"]
    wait_status(client, track_id, "ready")
    return track_id


def wait_render(client, track_id, n, status="ready", timeout=5.0):
    def check():
        r = client.get(f"/api/v1/tracks/{track_id}/renders/{n}")
        return r.status_code == 200 and r.json()["status"] == status and r.json()

    return wait_for(check, timeout)

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def screen_client(settings, tools, tmp_path):
    static = tmp_path / "static"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text("<!doctype html><title>octave-ctl</title>", encoding="utf-8")
    (static / "assets" / "app.js").write_text("console.log('hi')", encoding="utf-8")
    with TestClient(create_app(replace(settings, static_dir=static), tools=tools)) as c:
        yield c


def test_screen_opens_at_the_root(screen_client):
    r = screen_client.get("/")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    assert "octave-ctl" in r.text
    assert screen_client.get("/assets/app.js").status_code == 200


def test_api_and_health_are_not_shadowed_by_the_screen(screen_client):
    assert screen_client.get("/healthz").json()["status"] == "ok"
    assert screen_client.get("/api/v1/config").json()["key_max"] == 36
    assert screen_client.get("/api/v1/tracks").json() == {"tracks": []}
    missing = screen_client.get("/api/v1/nope")
    assert (missing.status_code, missing.json()["code"]) == (404, "not_found")
    assert screen_client.get("/no-such-file.js").status_code == 404


def test_without_a_static_folder_only_the_api_is_served(client):
    assert client.get("/").status_code == 404
    assert client.get("/healthz").status_code == 200

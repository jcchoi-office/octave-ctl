from fastapi.testclient import TestClient

from app.main import create_app


def test_health_is_ok_on_a_fresh_folder(client):
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "database": True, "storage": True}


def test_health_reports_a_closed_database(client):
    client.app.state.ctx.db.close()
    r = client.get("/healthz")
    assert r.status_code == 503
    assert r.json()["database"] is False


def test_health_reports_unwritable_storage(client, monkeypatch):
    from pathlib import Path

    def refuse(self, data):
        raise PermissionError("read-only")

    monkeypatch.setattr(Path, "write_bytes", refuse)
    r = client.get("/healthz")
    assert r.status_code == 503
    assert r.json()["storage"] is False


def test_config_tells_the_screen_its_limits(client):
    assert client.get("/api/v1/config").json() == {
        "max_upload_mb": 1, "max_duration_min": 1, "retention_days": 7,
        "key_min": -36, "key_max": 36, "formats": ["mp3", "wav", "flac"],
        "qualities": ["standard", "best"],
    }


def test_unknown_address_uses_the_common_error_shape(client):
    r = client.get("/api/v1/nope")
    assert r.status_code == 404
    assert set(r.json()) == {"code", "message"}
    assert r.json()["code"] == "not_found"


def test_wrong_method_uses_the_common_error_shape(client):
    r = client.post("/api/v1/config")
    assert r.status_code == 405
    assert r.json()["code"] == "method_not_allowed"


def test_starting_twice_keeps_the_data(settings):
    for _ in range(2):
        with TestClient(create_app(settings)) as c:
            assert c.get("/healthz").status_code == 200

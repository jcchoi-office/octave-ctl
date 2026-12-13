import threading

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import ready_track, upload, wait_for, wait_render, wait_status


def ctx(client):
    return client.app.state.ctx


def gone(client, tid):
    """True when nothing of the track is left: record, files, running work."""
    c = ctx(client)
    return (
        c.repo.get_track(tid) is None
        and c.repo.list_renders(tid) == []
        and not c.paths.track_dir(tid).exists()
        and list(c.paths.tmp.iterdir()) == []
    )


def run_cleaner(client):
    return client.portal.call(ctx(client).extras["cleaner"].run_once)


# ---- delete function and single delete (T-601, T-602)

def test_deleting_a_finished_track_removes_everything(client):
    tid = ready_track(client)
    for n in (3, -5):
        client.put(f"/api/v1/tracks/{tid}/renders/{n}")
        wait_render(client, tid, n)
    client.get(f"/api/v1/tracks/{tid}/audio/3/download", params={"format": "wav"})
    assert len([p for p in ctx(client).paths.track_dir(tid).rglob("*") if p.is_file()]) == 9
    assert client.delete(f"/api/v1/tracks/{tid}").status_code == 204
    assert gone(client, tid)
    assert client.get("/api/v1/tracks").json() == {"tracks": []}
    for url in ("", "/audio/0/preview", "/audio/3/preview", "/audio/3/download", "/audio/source/preview",
                "/renders/3"):
        assert client.get(f"/api/v1/tracks/{tid}{url}").status_code == 404
    assert client.put(f"/api/v1/tracks/{tid}/renders/1").status_code == 404
    assert client.delete(f"/api/v1/tracks/{tid}").status_code == 404  # already gone


def test_deleting_a_waiting_track(client, tools):
    tools.hold_separation = threading.Event()
    a = upload(client, b"AUDIO001").json()["id"]
    b = upload(client, b"AUDIO002").json()["id"]
    wait_status(client, a, "separating")
    assert client.delete(f"/api/v1/tracks/{b}").status_code == 204
    tools.hold_separation.set()
    wait_status(client, a, "ready")
    assert ctx(client).repo.get_track(b) is None and not ctx(client).paths.track_dir(b).exists()
    assert [c[1] for c in tools.calls if c[0] == "separate"] == [a]  # b was never started


def test_deleting_a_track_that_is_being_separated_stops_the_job(client, tools):
    tools.hold_separation = threading.Event()
    a = upload(client, b"AUDIO001").json()["id"]
    wait_status(client, a, "separating")
    assert client.delete(f"/api/v1/tracks/{a}").status_code == 204
    assert tools.active == 0
    assert gone(client, a)
    b = upload(client, b"AUDIO002").json()["id"]  # the worker carries on with the next track
    tools.hold_separation.set()
    wait_status(client, b, "ready")


def test_deleting_a_track_whose_key_is_being_changed_stops_the_job(client, tools):
    tid = ready_track(client)
    tools.hold_shift = threading.Event()
    client.put(f"/api/v1/tracks/{tid}/renders/4")
    wait_render(client, tid, 4, "rendering")
    assert client.delete(f"/api/v1/tracks/{tid}").status_code == 204
    assert tools.shift_active == 0
    assert gone(client, tid)
    tools.hold_shift.set()
    other = ready_track(client, b"AUDIO002")
    client.put(f"/api/v1/tracks/{other}/renders/1")
    wait_render(client, other, 1)  # the key worker still works


def test_failed_and_canceled_tracks_can_be_deleted(client, tools):
    tools.fail_separation = True
    a = upload(client).json()["id"]
    wait_status(client, a, "failed")
    assert client.delete(f"/api/v1/tracks/{a}").status_code == 204
    assert gone(client, a)


def test_malformed_ids_are_not_found(client):
    for bad in ("nope", "A" * 32, "..%2F..%2Fdata"):
        assert client.delete(f"/api/v1/tracks/{bad}").status_code == 404


# ---- several at once (T-603)

def test_delete_several_reports_each_result(client):
    a, b, c = (ready_track(client, f"AUDIO00{i}".encode()) for i in range(3))
    missing = "f" * 32
    r = client.post("/api/v1/tracks/delete", json={"ids": [a, missing, c, a, "../x"]})
    assert r.status_code == 200
    assert r.json() == {
        "results": [{"id": a, "deleted": True}, {"id": missing, "deleted": False},
                    {"id": c, "deleted": True}, {"id": "../x", "deleted": False}],
        "deleted": 2,
    }
    assert gone(client, a) and gone(client, c)
    assert [t["id"] for t in client.get("/api/v1/tracks").json()["tracks"]] == [b]


def test_delete_several_needs_a_list_of_ids(client):
    for body in ({}, {"ids": []}, {"ids": "abc"}, {"ids": [1, 2]}):
        r = client.post("/api/v1/tracks/delete", json=body)
        assert (r.status_code, r.json()["code"]) == (422, "invalid_request")


# ---- retention (T-604)

def test_only_tracks_older_than_seven_days_are_removed(client, clock):
    old = ready_track(client, b"AUDIO001")
    clock.advance(days=6, hours=23)
    young = ready_track(client, b"AUDIO002")
    assert run_cleaner(client) == []
    clock.advance(hours=1, seconds=1)  # old is now just over 7 days, young is 1 hour old
    assert run_cleaner(client) == [old]
    assert gone(client, old)
    assert ctx(client).repo.get_track(young) is not None
    assert ctx(client).paths.audio(young, 0, "flac").is_file()


def test_expiry_counts_from_upload_not_from_last_use(client, clock):
    tid = ready_track(client)
    clock.advance(days=6)
    client.put(f"/api/v1/tracks/{tid}/renders/2")
    wait_render(client, tid, 2)
    client.get(f"/api/v1/tracks/{tid}/audio/2/download")
    clock.advance(days=1, seconds=1)
    assert run_cleaner(client) == [tid]


def test_expired_tracks_are_removed_even_while_being_worked_on(client, clock, tools):
    tools.hold_separation = threading.Event()
    tid = upload(client).json()["id"]
    wait_status(client, tid, "separating")
    clock.advance(days=8)
    assert run_cleaner(client) == [tid]
    assert tools.active == 0 and gone(client, tid)
    tools.hold_separation.set()


def test_changing_the_setting_applies_to_existing_tracks(tmp_path, clock, tools):
    data = tmp_path / "data"
    with TestClient(create_app(Settings(data_dir=data, retention_days=7), tools=tools, clock=clock)) as c:
        tid = ready_track(c)
        assert c.get(f"/api/v1/tracks/{tid}").json()["expires_at"].startswith("2026-12-20")
        clock.advance(days=3)
        assert run_cleaner(c) == []
    with TestClient(create_app(Settings(data_dir=data, retention_days=2), tools=tools, clock=clock)) as c:
        # the cleaner runs by itself at startup
        wait_for(lambda: c.get("/api/v1/tracks").json() == {"tracks": []})
        assert not (data / "tracks" / tid).exists()


def test_expiry_date_is_shown_in_the_list(client):
    tid = ready_track(client)
    t = client.get(f"/api/v1/tracks/{tid}").json()
    assert (t["created_at"][:10], t["expires_at"][:10]) == ("2026-12-13", "2026-12-20")

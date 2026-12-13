import threading

import pytest
from fastapi.testclient import TestClient

from app.api import tracks as tracks_api
from app.api.tracks import clean_name
from app.jobs.separation import SEPARATION_FAILED
from app.main import create_app
from app.store.recovery import INTERRUPTED
from tests.conftest import upload, wait_for, wait_status

MB = 1024 * 1024


def ctx(client):
    return client.app.state.ctx


def files_in(path):
    return sorted(p.relative_to(path).as_posix() for p in path.rglob("*") if p.is_file())


# ---- upload (T-301)

def test_upload_is_accepted_and_separated(client, tools):
    r = upload(client, b"AUDIO001", "내 노래 (live).mp3")
    assert r.status_code == 201
    t = r.json()
    assert (t["name"], t["quality"], t["size_bytes"], t["duration_sec"]) == ("내 노래 (live).mp3", "standard", 8, 30.0)
    assert t["status"] in ("queued", "separating", "ready")
    assert t["expires_at"].startswith("2026-12-20T")  # 7 days after the upload
    done = wait_status(client, t["id"], "ready")
    assert (done["progress"], done["error"], done["queue_position"]) == (1.0, None, None)
    # exactly the agreed files, stored under the server's id, and no vocal track
    assert files_in(ctx(client).paths.track_dir(t["id"])) == ["mr.flac", "mr.mp3", "source", "source.mp3"]
    assert files_in(ctx(client).paths.tmp) == []
    assert ("separate", t["id"], "standard") in tools.calls


def test_quality_choice_reaches_the_separator(client, tools):
    t = upload(client, quality="best").json()
    wait_status(client, t["id"], "ready")
    assert ("separate", t["id"], "best") in tools.calls
    assert upload(client, quality="ultra").status_code == 422


def test_non_audio_is_refused_and_nothing_is_kept(client):
    r = upload(client, b"NOTAUDIO" + b"x" * 100, "song.mp3")
    assert r.status_code == 400
    assert r.json()["code"] == "not_audio"
    assert client.get("/api/v1/tracks").json() == {"tracks": []}
    assert files_in(ctx(client).paths.data_dir / "tracks") == []
    assert files_in(ctx(client).paths.tmp) == []


def test_empty_file_is_refused(client):
    r = upload(client, b"")
    assert (r.status_code, r.json()["code"]) == (400, "empty_file")


def test_oversized_upload_is_refused_by_declared_size(client):
    r = upload(client, b"x" * (MB + 1))  # the test limit is 1 MB
    assert (r.status_code, r.json()["code"]) == (413, "file_too_large")
    assert "1MB" in r.json()["message"]
    assert files_in(ctx(client).paths.tmp) == []


def test_oversized_upload_is_cut_off_while_streaming(client):
    def chunks():
        for _ in range(5):
            yield b"x" * (300 * 1024)  # no Content-Length: the server has to count

    r = client.post("/api/v1/tracks", params={"name": "a.mp3"}, content=chunks())
    assert (r.status_code, r.json()["code"]) == (413, "file_too_large")
    assert files_in(ctx(client).paths.tmp) == []
    assert client.get("/api/v1/tracks").json() == {"tracks": []}


def test_too_long_is_refused(client, tools):
    tools.durations[b"LONGSONG"] = 61.0  # the test limit is 1 minute
    r = upload(client, b"LONGSONG")
    assert (r.status_code, r.json()["code"]) == (413, "too_long")
    tools.durations[b"LONGSONG"] = 60.0
    assert upload(client, b"LONGSONG").status_code == 201


def test_full_disk_is_refused(client, monkeypatch):
    monkeypatch.setattr(type(ctx(client).paths), "free_bytes", lambda self: tracks_api.MIN_FREE_BYTES - 1)
    r = upload(client)
    assert (r.status_code, r.json()["code"]) == (507, "disk_full")


@pytest.mark.parametrize("raw,clean", [
    ("../../etc/passwd", "passwd"), ("C:\\Users\\me\\노래.mp3", "노래.mp3"), ("a\x00b\nc.mp3", "abc.mp3"),
    ("", "노래"), (None, "노래"), ("...", "노래"), ("x" * 300, "x" * 200),
])
def test_names_are_cleaned_and_never_used_as_paths(raw, clean):
    assert clean_name(raw) == clean


def test_the_uploaded_name_does_not_appear_on_disk(client):
    t = upload(client, name="../../evil name.mp3").json()
    wait_status(client, t["id"], "ready")
    assert t["name"] == "evil name.mp3"
    names = [p.name for p in ctx(client).paths.data_dir.rglob("*")]
    assert not any("evil" in n for n in names)


# ---- list and get (T-302)

def test_list_shows_newest_first_with_queue_positions(client, tools):
    tools.hold_separation = threading.Event()
    ids = [upload(client, f"AUDIO00{i}".encode()).json()["id"] for i in range(3)]
    wait_status(client, ids[0], "separating")
    listed = client.get("/api/v1/tracks").json()["tracks"]
    assert [t["id"] for t in listed] == ids[::-1]
    assert [(t["status"], t["queue_position"]) for t in listed] == [("queued", 2), ("queued", 1), ("separating", None)]
    assert 0 < listed[2]["progress"] < 1
    tools.hold_separation.set()
    for i in ids:
        wait_status(client, i, "ready")


def test_unknown_or_malformed_ids_are_not_found(client):
    for bad in ("a" * 32, "nope", "A" * 32, "..%2F..%2Fetc"):
        r = client.get(f"/api/v1/tracks/{bad}")
        assert (r.status_code, r.json()["code"]) == (404, "not_found")


# ---- worker (T-303)

def test_tracks_are_separated_one_at_a_time_in_upload_order(client, tools):
    tools.hold_separation = threading.Event()
    ids = [upload(client, f"AUDIO00{i}".encode()).json()["id"] for i in range(3)]
    wait_status(client, ids[0], "separating")
    tools.hold_separation.set()
    for i in ids:
        wait_status(client, i, "ready")
    assert [c[1] for c in tools.calls if c[0] == "separate"] == ids
    assert tools.max_active == 1


def test_failed_separation_leaves_a_reason_and_no_half_files(client, tools):
    tools.fail_separation = True
    t = upload(client).json()
    failed = wait_status(client, t["id"], "failed")
    assert (failed["error"], failed["progress"]) == (SEPARATION_FAILED, 0)
    assert files_in(ctx(client).paths.track_dir(t["id"])) == ["source"]
    assert files_in(ctx(client).paths.tmp) == []


def test_a_failure_does_not_block_the_next_track(client, tools):
    tools.fail_separation = True
    first = upload(client, b"AUDIO001").json()
    wait_status(client, first["id"], "failed")
    tools.fail_separation = False
    second = upload(client, b"AUDIO002").json()
    wait_status(client, second["id"], "ready")


# ---- cancel and retry (T-304)

def test_cancel_while_waiting(client, tools):
    tools.hold_separation = threading.Event()
    a = upload(client, b"AUDIO001").json()["id"]
    b = upload(client, b"AUDIO002").json()["id"]
    wait_status(client, a, "separating")
    r = client.post(f"/api/v1/tracks/{b}/cancel")
    assert (r.status_code, r.json()["status"]) == (200, "canceled")
    tools.hold_separation.set()
    wait_status(client, a, "ready")
    assert client.get(f"/api/v1/tracks/{b}").json()["status"] == "canceled"
    assert [c[1] for c in tools.calls if c[0] == "separate"] == [a]


def test_cancel_while_separating_stops_the_job(client, tools):
    tools.hold_separation = threading.Event()
    a = upload(client).json()["id"]
    wait_status(client, a, "separating")
    r = client.post(f"/api/v1/tracks/{a}/cancel")
    assert (r.status_code, r.json()["status"], r.json()["progress"]) == (200, "canceled", 0)
    assert tools.active == 0  # the job is gone by the time the request returns
    assert files_in(ctx(client).paths.track_dir(a)) == ["source"]
    assert files_in(ctx(client).paths.tmp) == []
    b = upload(client, b"AUDIO002").json()["id"]  # the worker is free for the next one
    tools.hold_separation.set()
    wait_status(client, b, "ready")


def test_retry_after_failure_and_after_cancel(client, tools):
    tools.fail_separation = True
    a = upload(client).json()["id"]
    wait_status(client, a, "failed")
    tools.fail_separation = False
    r = client.post(f"/api/v1/tracks/{a}/retry")
    assert (r.status_code, r.json()["error"]) == (200, None)
    wait_status(client, a, "ready")

    tools.hold_separation = threading.Event()
    b = upload(client, b"AUDIO002").json()["id"]
    wait_status(client, b, "separating")
    client.post(f"/api/v1/tracks/{b}/cancel")
    tools.hold_separation = None
    assert client.post(f"/api/v1/tracks/{b}/retry").status_code == 200
    wait_status(client, b, "ready")


def test_cancel_and_retry_are_refused_in_other_states(client):
    a = upload(client).json()["id"]
    wait_status(client, a, "ready")
    for action, code in (("cancel", "not_cancelable"), ("retry", "not_retryable")):
        r = client.post(f"/api/v1/tracks/{a}/{action}")
        assert (r.status_code, r.json()["code"]) == (409, code)
    assert client.post(f"/api/v1/tracks/{'f' * 32}/cancel").status_code == 404


# ---- lifecycle (T-305)

def test_shutdown_stops_the_job_and_restart_marks_it_failed(settings, clock, tools):
    tools.hold_separation = threading.Event()
    with TestClient(create_app(settings, tools=tools, clock=clock)) as c:
        a = upload(c, b"AUDIO001").json()["id"]
        b = upload(c, b"AUDIO002").json()["id"]
        wait_status(c, a, "separating")
    assert tools.active == 0  # nothing keeps running after shutdown

    with TestClient(create_app(settings, tools=tools, clock=clock)) as c:
        t = c.get(f"/api/v1/tracks/{a}").json()
        assert (t["status"], t["error"]) == ("failed", INTERRUPTED)
        tools.hold_separation.set()
        wait_status(c, b, "ready")  # the one that was waiting is picked up again
        assert c.post(f"/api/v1/tracks/{a}/retry").status_code == 200
        wait_status(c, a, "ready")


# ---- whole flow through the API only (T-306)

def test_upload_wait_separate_ready_flow(client, tools):
    tools.hold_separation = threading.Event()
    first = upload(client, b"AUDIO001", "첫 곡.flac", "best").json()
    second = upload(client, b"AUDIO002", "둘째 곡.m4a").json()
    wait_status(client, first["id"], "separating")
    assert client.get(f"/api/v1/tracks/{second['id']}").json()["queue_position"] == 1
    seen = wait_for(lambda: client.get(f"/api/v1/tracks/{first['id']}").json()["progress"] > 0)
    assert seen
    tools.hold_separation.set()
    for t in (first, second):
        assert wait_status(client, t["id"], "ready")["progress"] == 1.0
    listed = client.get("/api/v1/tracks").json()["tracks"]
    assert [(t["name"], t["status"]) for t in listed] == [("둘째 곡.m4a", "ready"), ("첫 곡.flac", "ready")]

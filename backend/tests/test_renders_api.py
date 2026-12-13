import threading

from app.jobs.rendering import RENDER_FAILED
from tests.conftest import ready_track, upload, wait_render, wait_status


def ctx(client):
    return client.app.state.ctx


def put(client, tid, n):
    return client.put(f"/api/v1/tracks/{tid}/renders/{n}")


# ---- request and status (T-401)

def test_first_request_is_accepted_and_second_is_served_from_what_exists(client, tools):
    tid = ready_track(client)
    r = put(client, tid, 3)
    assert (r.status_code, r.json()["semitones"]) == (202, 3)
    assert wait_render(client, tid, 3) == {"semitones": 3, "status": "ready", "error": None}
    again = put(client, tid, 3)
    assert (again.status_code, again.json()["status"]) == (200, "ready")
    assert [c for c in tools.calls if c[0] == "shift"] == [("shift", "mr.flac", 3)]  # made once


def test_key_zero_needs_no_conversion(client, tools):
    tid = ready_track(client)
    assert (put(client, tid, 0).status_code, put(client, tid, 0).json()["status"]) == (200, "ready")
    assert client.get(f"/api/v1/tracks/{tid}/renders/0").json()["status"] == "ready"
    assert not [c for c in tools.calls if c[0] == "shift"]
    assert ctx(client).repo.list_renders(tid) == []


def test_keys_outside_three_octaves_are_refused(client):
    tid = ready_track(client)
    for bad in (37, -37, 100):
        r = put(client, tid, bad)
        assert (r.status_code, r.json()["code"]) == (422, "invalid_key")
    for bad in ("abc", "1.5"):
        assert put(client, tid, bad).status_code == 422
    for edge in (-36, 36):
        assert put(client, tid, edge).status_code == 202


def test_track_must_be_separated_first(client, tools):
    tools.hold_separation = threading.Event()
    tid = upload(client).json()["id"]
    wait_status(client, tid, "separating")
    r = put(client, tid, 2)
    assert (r.status_code, r.json()["code"]) == (409, "track_not_ready")
    tools.hold_separation.set()
    assert put(client, "f" * 32, 2).status_code == 404


def test_status_of_a_key_nobody_asked_for_is_not_found(client):
    tid = ready_track(client)
    assert client.get(f"/api/v1/tracks/{tid}/renders/5").status_code == 404


def test_list_shows_the_keys_that_exist(client):
    tid = ready_track(client)
    for n in (2, -5):
        put(client, tid, n)
        wait_render(client, tid, n)
    t = client.get(f"/api/v1/tracks/{tid}").json()
    assert [(r["semitones"], r["status"]) for r in t["renders"]] == [(-5, "ready"), (2, "ready")]


# ---- worker (T-402)

def test_result_files_come_from_the_key_zero_original(client, tools):
    tid = ready_track(client)
    for n in (3, 4, -12):
        put(client, tid, n)
        wait_render(client, tid, n)
    paths = ctx(client).paths
    original = paths.audio(tid, 0, "flac").read_bytes()
    for n in (3, 4, -12):
        flac = paths.audio(tid, n, "flac").read_bytes()
        assert flac == f"flac|SHIFT{n:+d}:".encode() + original  # shifted once, straight from key 0
        assert paths.audio(tid, n, "mp3").read_bytes() == b"mp3|" + flac
    assert {c[1] for c in tools.calls if c[0] == "shift"} == {"mr.flac"}
    assert list(paths.tmp.iterdir()) == []


def test_failed_conversion_leaves_a_reason_and_can_be_asked_again(client, tools):
    tid = ready_track(client)
    tools.fail_shift = True
    put(client, tid, 7)
    assert wait_render(client, tid, 7, "failed")["error"] == RENDER_FAILED
    assert not ctx(client).paths.audio(tid, 7, "flac").exists()
    tools.fail_shift = False
    assert put(client, tid, 7).status_code == 202
    wait_render(client, tid, 7)


def test_key_changes_run_while_another_track_is_being_separated(client, tools):
    done = ready_track(client, b"AUDIO001")
    tools.hold_separation = threading.Event()
    busy = upload(client, b"AUDIO002").json()["id"]
    wait_status(client, busy, "separating")
    put(client, done, 5)
    wait_render(client, done, 5)  # finishes although the separation worker is busy
    assert client.get(f"/api/v1/tracks/{busy}").json()["status"] == "separating"
    tools.hold_separation.set()
    wait_status(client, busy, "ready")


# ---- only the latest request survives (T-403)

def test_rapid_requests_keep_only_the_last_key(client, tools):
    tid = ready_track(client)
    tools.hold_shift = threading.Event()
    for n in (1, 2, 3):
        assert put(client, tid, n).status_code == 202
    assert tools.shift_active <= 1
    tools.hold_shift.set()
    wait_render(client, tid, 3)
    paths = ctx(client).paths
    assert [(r.semitones, r.status) for r in ctx(client).repo.list_renders(tid)] == [(3, "ready")]
    for n in (1, 2):
        assert client.get(f"/api/v1/tracks/{tid}/renders/{n}").status_code == 404
        assert not paths.audio(tid, n, "flac").exists() and not paths.audio(tid, n, "mp3").exists()
    assert list(paths.tmp.iterdir()) == []
    assert tools.max_shift_active == 1


def test_asking_for_the_same_key_again_does_not_restart_it(client, tools):
    tid = ready_track(client)
    tools.hold_shift = threading.Event()
    put(client, tid, 4)
    wait_render(client, tid, 4, "rendering")
    assert put(client, tid, 4).status_code == 202
    tools.hold_shift.set()
    wait_render(client, tid, 4)
    assert len([c for c in tools.calls if c[0] == "shift"]) == 1


def test_finished_keys_are_kept_when_a_new_one_is_requested(client):
    tid = ready_track(client)
    put(client, tid, 1)
    wait_render(client, tid, 1)
    put(client, tid, 2)
    wait_render(client, tid, 2)
    assert [r.semitones for r in ctx(client).repo.list_renders(tid)] == [1, 2]
    assert ctx(client).paths.audio(tid, 1, "flac").exists()


def test_other_tracks_are_not_affected(client, tools):
    a = ready_track(client, b"AUDIO001")
    b = ready_track(client, b"AUDIO002")
    tools.hold_shift = threading.Event()
    put(client, a, 5)
    wait_render(client, a, 5, "rendering")
    put(client, b, 6)          # waits behind a's conversion
    put(client, b, 7)          # replaces b's +6 only
    tools.hold_shift.set()
    wait_render(client, a, 5)
    wait_render(client, b, 7)
    assert [r.semitones for r in ctx(client).repo.list_renders(a)] == [5]
    assert [r.semitones for r in ctx(client).repo.list_renders(b)] == [7]

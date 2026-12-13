from datetime import UTC, datetime, timedelta

import pytest

from app.store.db import Database
from app.store.paths import InvalidKey, InvalidTrackId, Paths, check_key, key_label, new_track_id
from app.store.repo import Repo


class FakeClock:
    def __init__(self):
        self.now = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)

    def __call__(self):
        self.now += timedelta(milliseconds=1)  # every call is later than the one before
        return self.now

    def advance(self, **kw):
        self.now += timedelta(**kw)


@pytest.fixture
def paths(tmp_path):
    p = Paths(tmp_path)
    p.ensure()
    return p


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def repo(paths, clock):
    return Repo(Database(paths.db), clock)


# ---- paths

def test_track_ids_are_32_hex_chars():
    assert len(new_track_id()) == 32
    assert new_track_id() != new_track_id()


@pytest.mark.parametrize("bad", ["", "abc", "../" + "a" * 29, "A" * 32, "a" * 31, "a" * 33,
                                 "a" * 31 + "/", "g" * 32, None, 5])
def test_bad_track_ids_never_become_paths(paths, bad):
    with pytest.raises(InvalidTrackId):
        paths.track_dir(bad)


@pytest.mark.parametrize("bad", [37, -37, 1.0, "3", None, True, 100])
def test_bad_keys_never_become_paths(paths, bad):
    with pytest.raises(InvalidKey):
        check_key(bad)
    with pytest.raises(InvalidKey):
        paths.audio("a" * 32, bad, "flac")


def test_key_labels():
    assert [key_label(n) for n in (-36, -1, 0, 3, 36)] == ["-36", "-1", "0", "+3", "+36"]


def test_layout_matches_design(paths):
    tid = "a" * 32
    root = paths.tracks / tid
    assert paths.source(tid) == root / "source"
    assert paths.source_mp3(tid) == root / "source.mp3"
    assert paths.audio(tid, 0, "flac") == root / "mr.flac"
    assert paths.audio(tid, 0, "mp3") == root / "mr.mp3"
    assert paths.audio(tid, 3, "flac") == root / "renders" / "+3.flac"
    assert paths.audio(tid, -12, "mp3") == root / "renders" / "-12.mp3"
    assert paths.audio(tid, 0, "wav") == root / "exports" / "0.wav"
    assert paths.audio(tid, 3, "wav") == root / "exports" / "+3.wav"
    with pytest.raises(ValueError):
        paths.audio(tid, 3, "ogg")


def test_all_paths_stay_inside_data_dir(paths):
    tid = new_track_id()
    for p in (paths.source(tid), paths.audio(tid, -36, "wav"), paths.new_tmp_file("x")):
        assert paths.data_dir in p.parents


def test_publish_moves_a_finished_file_into_place(paths):
    tid = new_track_id()
    tmp = paths.new_tmp_file("up")
    tmp.write_bytes(b"data")
    paths.publish(tmp, paths.audio(tid, 5, "flac"))
    assert paths.audio(tid, 5, "flac").read_bytes() == b"data"
    assert not tmp.exists()


def test_discard_removes_the_whole_track_folder(paths):
    tid = new_track_id()
    paths.audio(tid, 5, "flac").parent.mkdir(parents=True)
    paths.audio(tid, 5, "flac").write_bytes(b"x")
    paths.discard_track_dir(tid)
    assert not paths.track_dir(tid).exists()
    assert list(paths.tmp.iterdir()) == []
    paths.discard_track_dir(tid)  # already gone: no error


# ---- repo

def test_new_track_waits_in_line(repo):
    t = repo.add_track("a" * 32, "노래.mp3", 10, 3.5, "standard")
    assert (t.status, t.progress, t.error, t.original_name) == ("queued", 0, None, "노래.mp3")
    assert repo.get_track("b" * 32) is None


def test_tracks_are_claimed_oldest_first(repo):
    for c in "abc":
        repo.add_track(c * 32, c, 1, 1.0, "standard")
    assert repo.queue_positions() == {"a" * 32: 1, "b" * 32: 2, "c" * 32: 3}
    assert repo.claim_next_queued_track().id == "a" * 32
    assert repo.get_track("a" * 32).status == "separating"
    assert repo.claim_next_queued_track().id == "b" * 32
    assert repo.queue_positions() == {"c" * 32: 1}
    assert repo.claim_next_queued_track().id == "c" * 32
    assert repo.claim_next_queued_track() is None


def test_list_is_newest_first(repo):
    for c in "ab":
        repo.add_track(c * 32, c, 1, 1.0, "standard")
    assert [t.id[0] for t in repo.list_tracks()] == ["b", "a"]


def test_status_change_can_be_conditional(repo):
    repo.add_track("a" * 32, "a", 1, 1.0, "best")
    assert not repo.set_track_status("a" * 32, "failed", only_if=("separating",))
    assert repo.set_track_status("a" * 32, "canceled", only_if=("queued", "separating"))
    assert repo.get_track("a" * 32).status == "canceled"


def test_progress_only_moves_while_separating(repo):
    repo.add_track("a" * 32, "a", 1, 1.0, "standard")
    repo.set_track_progress("a" * 32, 0.5)
    assert repo.get_track("a" * 32).progress == 0
    repo.claim_next_queued_track()
    repo.set_track_progress("a" * 32, 1.7)
    assert repo.get_track("a" * 32).progress == 1.0


def test_expired_tracks_are_found_by_upload_time(repo, clock):
    repo.add_track("a" * 32, "old", 1, 1.0, "standard")
    clock.advance(days=6)
    repo.add_track("b" * 32, "new", 1, 1.0, "standard")
    assert repo.expired_track_ids(7) == []
    clock.advance(days=1, seconds=1)
    assert repo.expired_track_ids(7) == ["a" * 32]
    assert repo.expired_track_ids(1) == ["a" * 32, "b" * 32]


def test_renders_queue_and_retry(repo):
    repo.add_track("a" * 32, "a", 1, 1.0, "standard")
    assert repo.add_render("a" * 32, 3).status == "queued"
    assert repo.claim_next_queued_render().semitones == 3
    assert repo.get_render("a" * 32, 3).status == "rendering"
    assert repo.claim_next_queued_render() is None
    repo.set_render_status("a" * 32, 3, "failed", "boom")
    assert repo.add_render("a" * 32, 3).status == "queued"
    assert repo.get_render("a" * 32, 3).error is None
    assert repo.delete_render("a" * 32, 3)
    assert repo.list_renders("a" * 32) == []
    with pytest.raises(InvalidKey):
        repo.add_render("a" * 32, 40)


def test_deleting_a_track_deletes_its_renders(repo):
    repo.add_track("a" * 32, "a", 1, 1.0, "standard")
    repo.add_render("a" * 32, -5)
    assert repo.delete_track("a" * 32)
    assert repo.list_renders() == []
    assert not repo.delete_track("a" * 32)

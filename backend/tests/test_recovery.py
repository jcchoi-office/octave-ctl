from app.store.recovery import FILES_MISSING, INTERRUPTED, recover

A, B, C = "a" * 32, "b" * 32, "c" * 32


def _touch(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x")


def _ready(paths, repo, tid):
    repo.add_track(tid, "x.mp3", 1, 1.0, "standard")
    _touch(paths.source(tid))
    for p in (paths.audio(tid, 0, "flac"), paths.audio(tid, 0, "mp3"), paths.source_mp3(tid)):
        _touch(p)
    repo.set_track_status(tid, "ready", progress=1.0)


def test_interrupted_separation_becomes_failed_and_retryable(paths, repo):
    repo.add_track(A, "x.mp3", 1, 1.0, "standard")
    _touch(paths.source(A))
    repo.claim_next_queued_track()
    repo.set_track_progress(A, 0.4)
    assert recover(paths, repo)["interrupted"] == 1
    t = repo.get_track(A)
    assert (t.status, t.error, t.progress) == ("failed", INTERRUPTED, 0)
    assert paths.source(A).exists()


def test_waiting_tracks_keep_waiting(paths, repo):
    repo.add_track(A, "x.mp3", 1, 1.0, "standard")
    _touch(paths.source(A))
    recover(paths, repo)
    assert repo.get_track(A).status == "queued"


def test_unfinished_key_changes_are_dropped(paths, repo):
    _ready(paths, repo, A)
    repo.add_render(A, 3)
    repo.add_render(A, 5)
    repo.claim_next_queued_render()
    _touch(paths.audio(A, 3, "flac"))  # a leftover that was never finished
    assert recover(paths, repo)["renders_dropped"] == 2
    assert repo.list_renders(A) == []
    assert not paths.audio(A, 3, "flac").exists()


def test_tmp_is_emptied(paths, repo):
    _touch(paths.tmp / "upload-1")
    _touch(paths.tmp / "sep-1" / "no_vocals.wav")
    assert recover(paths, repo)["tmp_removed"] == 2
    assert list(paths.tmp.iterdir()) == []


def test_folders_without_a_record_are_removed(paths, repo):
    _ready(paths, repo, A)
    _touch(paths.source(B))
    _touch(paths.tracks / "stray.txt")
    assert recover(paths, repo)["orphans_removed"] == 2
    assert sorted(p.name for p in paths.tracks.iterdir()) == [A]


def test_done_records_without_files_are_corrected(paths, repo):
    _ready(paths, repo, A)
    paths.audio(A, 0, "flac").unlink()
    _ready(paths, repo, B)
    for n, fmts in ((2, ("flac", "mp3")), (4, ("flac",))):
        repo.add_render(B, n)
        repo.set_render_status(B, n, "ready")
        for f in fmts:
            _touch(paths.audio(B, n, f))
    report = recover(paths, repo)
    assert report["broken_tracks"] == 1 and report["renders_dropped"] == 1
    assert (repo.get_track(A).status, repo.get_track(A).error) == ("failed", FILES_MISSING)
    assert repo.get_track(B).status == "ready"
    assert [r.semitones for r in repo.list_renders(B)] == [2]


def test_healthy_data_is_left_alone(paths, repo):
    _ready(paths, repo, A)
    repo.add_render(A, 2)
    repo.set_render_status(A, 2, "ready")
    _touch(paths.audio(A, 2, "flac"))
    _touch(paths.audio(A, 2, "mp3"))
    repo.add_render(A, 7)
    repo.set_render_status(A, 7, "failed", "boom")
    assert not any(recover(paths, repo).values())
    assert [(r.semitones, r.status) for r in repo.list_renders(A)] == [(2, "ready"), (7, "failed")]

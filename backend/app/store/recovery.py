"""Put the data folder back into a consistent state at startup (ARCH section 4).

The database is the source of truth: files without a record are removed, and
records whose files are missing are corrected.
"""

from __future__ import annotations

import logging
import shutil

from app.store.paths import Paths, is_track_id
from app.store.repo import Repo

log = logging.getLogger(__name__)

INTERRUPTED = "서버가 다시 시작되어 작업이 중단되었습니다. 다시 시도해 주세요."
FILES_MISSING = "저장된 파일을 찾을 수 없습니다. 곡을 지우고 다시 올려 주세요."


def recover(paths: Paths, repo: Repo) -> dict[str, int]:
    paths.ensure()
    report = {"tmp_removed": 0, "orphans_removed": 0, "interrupted": 0, "renders_dropped": 0,
              "broken_tracks": 0}

    # 1. Anything in tmp/ belongs to a job that no longer exists.
    for entry in paths.tmp.iterdir():
        if entry.is_dir():
            shutil.rmtree(entry, ignore_errors=True)
        else:
            entry.unlink(missing_ok=True)
        report["tmp_removed"] += 1

    # 2. Track folders the database does not know about.
    known = repo.track_ids()
    for entry in paths.tracks.iterdir():
        if entry.name not in known:
            if entry.is_dir():
                shutil.rmtree(entry, ignore_errors=True)
            else:
                entry.unlink(missing_ok=True)
            report["orphans_removed"] += 1

    for track in repo.list_tracks():
        if not is_track_id(track.id):
            continue
        # 3. A separation that was running when the server stopped.
        if track.status == "separating":
            repo.set_track_status(track.id, "failed", error=INTERRUPTED, progress=0.0)
            report["interrupted"] += 1
            continue
        # 4. Records that say "done" but whose files are gone.
        if track.status == "ready":
            needed = (paths.audio(track.id, 0, "flac"), paths.audio(track.id, 0, "mp3"),
                      paths.source_mp3(track.id))
            if not all(p.is_file() for p in needed):
                repo.set_track_status(track.id, "failed", error=FILES_MISSING, progress=0.0)
                report["broken_tracks"] += 1
        elif track.status in ("queued", "failed", "canceled"):
            if not paths.source(track.id).is_file():
                repo.set_track_status(track.id, "failed", error=FILES_MISSING, progress=0.0)
                report["broken_tracks"] += 1

    # 5. Key changes: unfinished ones are dropped (the user asks again),
    #    finished ones must have both files.
    for render in repo.list_renders():
        if render.status in ("queued", "rendering"):
            drop = True
        elif render.status == "ready":
            drop = not all(paths.audio(render.track_id, render.semitones, f).is_file()
                           for f in ("flac", "mp3"))
        else:
            drop = False
        if drop:
            repo.delete_render(render.track_id, render.semitones)
            for fmt in ("flac", "mp3", "wav"):
                paths.audio(render.track_id, render.semitones, fmt).unlink(missing_ok=True)
            report["renders_dropped"] += 1

    if any(report.values()):
        log.info("startup recovery: %s", report)
    return report

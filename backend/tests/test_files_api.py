import threading
from urllib.parse import unquote

import pytest

from app.api.files import content_disposition, download_name
from tests.conftest import ready_track, upload, wait_render, wait_status


def ctx(client):
    return client.app.state.ctx


def keyed(client, n, data=b"AUDIO001", name="노래.mp3"):
    tid = ready_track(client, data, name)
    if n:
        client.put(f"/api/v1/tracks/{tid}/renders/{n}")
        wait_render(client, tid, n)
    return tid


# ---- preview (T-501)

def test_preview_serves_the_mp3_of_each_key(client):
    tid = keyed(client, 3)
    paths = ctx(client).paths
    for n in (0, 3):
        r = client.get(f"/api/v1/tracks/{tid}/audio/{n}/preview")
        assert r.status_code == 200
        assert r.headers["content-type"] == "audio/mpeg"
        assert r.content == paths.audio(tid, n, "mp3").read_bytes()
    src = client.get(f"/api/v1/tracks/{tid}/audio/source/preview")
    assert src.content == paths.source_mp3(tid).read_bytes()


def test_preview_supports_seeking_with_range_requests(client):
    tid = keyed(client, 0)
    whole = ctx(client).paths.audio(tid, 0, "mp3").read_bytes()
    full = client.get(f"/api/v1/tracks/{tid}/audio/0/preview")
    assert full.headers["accept-ranges"] == "bytes"
    part = client.get(f"/api/v1/tracks/{tid}/audio/0/preview", headers={"Range": "bytes=4-9"})
    assert part.status_code == 206
    assert part.content == whole[4:10]
    assert part.headers["content-range"] == f"bytes 4-9/{len(whole)}"
    tail = client.get(f"/api/v1/tracks/{tid}/audio/0/preview", headers={"Range": "bytes=5-"})
    assert (tail.status_code, tail.content) == (206, whole[5:])
    src = client.get(f"/api/v1/tracks/{tid}/audio/source/preview", headers={"Range": "bytes=0-1"})
    assert src.status_code == 206


def test_keys_that_do_not_exist_are_not_found(client, tools):
    tid = keyed(client, 0)
    assert client.get(f"/api/v1/tracks/{tid}/audio/5/preview").status_code == 404
    assert client.get(f"/api/v1/tracks/{tid}/audio/5/download").status_code == 404
    assert client.get(f"/api/v1/tracks/{tid}/audio/99/preview").status_code == 422
    assert client.get(f"/api/v1/tracks/{'f' * 32}/audio/0/preview").status_code == 404
    tools.hold_shift = threading.Event()
    client.put(f"/api/v1/tracks/{tid}/renders/6")
    wait_render(client, tid, 6, "rendering")
    assert client.get(f"/api/v1/tracks/{tid}/audio/6/preview").status_code == 404  # not finished yet
    tools.hold_shift.set()


def test_nothing_is_served_before_separation_is_done(client, tools):
    tools.hold_separation = threading.Event()
    tid = upload(client).json()["id"]
    wait_status(client, tid, "separating")
    for url in ("audio/0/preview", "audio/source/preview", "audio/0/download"):
        assert client.get(f"/api/v1/tracks/{tid}/{url}").status_code == 404
    tools.hold_separation.set()


# ---- download (T-502)

@pytest.mark.parametrize("n", [0, 3])
def test_all_three_formats_can_be_downloaded(client, n):
    tid = keyed(client, n)
    paths = ctx(client).paths
    flac = paths.audio(tid, n, "flac").read_bytes()
    for fmt, media in (("mp3", "audio/mpeg"), ("flac", "audio/flac"), ("wav", "audio/wav")):
        r = client.get(f"/api/v1/tracks/{tid}/audio/{n}/download", params={"format": fmt})
        assert (r.status_code, r.headers["content-type"]) == (200, media)
        assert r.headers["content-disposition"].startswith("attachment;")
    wav = client.get(f"/api/v1/tracks/{tid}/audio/{n}/download", params={"format": "wav"})
    assert wav.content == b"wav|" + flac  # made from the lossless result
    assert client.get(f"/api/v1/tracks/{tid}/audio/{n}/download", params={"format": "flac"}).content == flac


def test_downloaded_mp3_is_byte_for_byte_what_was_previewed(client):
    tid = keyed(client, -12)
    preview = client.get(f"/api/v1/tracks/{tid}/audio/-12/preview").content
    download = client.get(f"/api/v1/tracks/{tid}/audio/-12/download", params={"format": "mp3"}).content
    assert download == preview
    assert client.get(f"/api/v1/tracks/{tid}/audio/-12/download").content == preview  # mp3 is the default


def test_wav_is_made_once_and_kept(client, tools):
    tid = keyed(client, 2)
    for _ in range(3):
        assert client.get(f"/api/v1/tracks/{tid}/audio/2/download", params={"format": "wav"}).status_code == 200
    assert len([c for c in tools.calls if c == ("encode", "+2.flac", "wav")]) == 1
    assert ctx(client).paths.audio(tid, 2, "wav").is_file()
    assert list(ctx(client).paths.tmp.iterdir()) == []


def test_unknown_format_is_refused(client):
    tid = keyed(client, 0)
    r = client.get(f"/api/v1/tracks/{tid}/audio/0/download", params={"format": "ogg"})
    assert (r.status_code, r.json()["code"]) == (422, "invalid_format")


# ---- file names (T-503)

@pytest.mark.parametrize("original,n,fmt,expected", [
    ("노래.mp3", 0, "mp3", "노래_MR.mp3"),
    ("노래.mp3", 3, "flac", "노래_MR_+3.flac"),
    ("노래.mp3", -12, "wav", "노래_MR_-12.wav"),
    ("내 노래 (live) [2024].FLAC", 36, "mp3", "내 노래 (live) [2024]_MR_+36.mp3"),
    ("ver.2 final.m4a", -1, "wav", "ver.2 final_MR_-1.wav"),
    ("no extension", 0, "mp3", "no extension_MR.mp3"),
    ("dots.in.name", 2, "mp3", "dots.in.name_MR_+2.mp3"),
    ('a"b;c%.ogg', 0, "flac", 'a"b;c%_MR.flac'),
])
def test_download_names(original, n, fmt, expected):
    assert download_name(original, n, fmt) == expected


def test_header_keeps_korean_spaces_and_special_characters():
    name = '내 노래 "최종";100%_MR_+3.flac'
    header = content_disposition(name)
    fallback = header.split('filename="')[1].split('"')[0]
    assert fallback.isascii() and '"' not in fallback and ";" not in fallback
    assert unquote(header.split("filename*=UTF-8''")[1]) == name


def test_download_response_carries_the_name(client):
    tid = keyed(client, 3, name="봄날 (inst).mp3")
    r = client.get(f"/api/v1/tracks/{tid}/audio/3/download", params={"format": "flac"})
    encoded = r.headers["content-disposition"].split("filename*=UTF-8''")[1]
    assert unquote(encoded) == "봄날 (inst)_MR_+3.flac"
    assert "content-disposition" not in client.get(f"/api/v1/tracks/{tid}/audio/3/preview").headers

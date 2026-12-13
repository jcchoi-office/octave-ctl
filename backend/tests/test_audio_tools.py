"""Real ffmpeg / rubberband on synthetic tones. Runs in the container (marker: tools)."""

import asyncio
import json
import math
import subprocess

import pytest

from app.audio.convert import encode
from app.audio.pitch import shift
from app.audio.probe import NotAudio, probe_duration

pytestmark = pytest.mark.tools


def make_tone(path, freq=440, seconds=3.0, extra=()):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    f"sine=f={freq}:r=44100:d={seconds}", "-ac", "2", *extra, str(path)], check=True)
    return path


def stream_info(path):
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
         "stream=codec_name,sample_rate,channels,bits_per_raw_sample,sample_fmt,bit_rate:format=duration",
         "-of", "json", str(path)])
    info = json.loads(out)
    return info["streams"][0] | {"duration": float(info["format"]["duration"])}


def peak_hz(path):
    import struct

    raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", "44100",
                                   "-ss", "0.5", "-t", "2", "-f", "s16le", "-"])
    samples = struct.unpack(f"<{len(raw) // 2}h", raw)
    # zero crossings are enough for a pure tone and need no numpy
    crossings = sum(1 for a, b in zip(samples, samples[1:], strict=False) if a < 0 <= b)
    return crossings / (len(samples) / 44100)


def test_probe_reads_length_whatever_the_file_is_called(tmp_path):
    tone = make_tone(tmp_path / "tone.mp3")
    disguised = tmp_path / "source"  # no extension at all
    disguised.write_bytes(tone.read_bytes())
    assert asyncio.run(probe_duration(disguised)) == pytest.approx(3.0, abs=0.1)


def test_probe_rejects_files_that_are_not_audio(tmp_path):
    text = tmp_path / "song.mp3"  # lies about being an mp3
    text.write_text("this is not audio at all " * 100)
    with pytest.raises(NotAudio):
        asyncio.run(probe_duration(text))
    empty = tmp_path / "empty.wav"
    empty.write_bytes(b"")
    with pytest.raises(NotAudio):
        asyncio.run(probe_duration(empty))


def test_probe_rejects_video_without_sound(tmp_path):
    video = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=black:s=64x64:d=1",
                    "-an", str(video)], check=True)
    with pytest.raises(NotAudio):
        asyncio.run(probe_duration(video))


@pytest.mark.parametrize("fmt,codec", [("flac", "flac"), ("mp3", "mp3"), ("wav", "pcm_s16le")])
def test_encode_produces_the_agreed_format(tmp_path, fmt, codec):
    src = make_tone(tmp_path / "in.wav", extra=("-ar", "48000", "-ac", "1"))  # mono 48k in
    dst = tmp_path / f"out.{fmt}.tmp"  # the name gives no hint of the format
    asyncio.run(encode(src, dst, fmt))
    info = stream_info(dst)
    assert info["codec_name"] == codec
    assert (int(info["sample_rate"]), info["channels"]) == (44100, 2)
    assert info["duration"] == pytest.approx(3.0, abs=0.06)
    if fmt == "mp3":
        assert int(info["bit_rate"]) == 320000
    else:
        assert info["sample_fmt"] in ("s16", "s16p")


@pytest.mark.parametrize("n", [-36, -12, -1, 1, 2, 12, 36])
def test_shift_moves_pitch_and_keeps_length(tmp_path, n):
    src = tmp_path / "mr.flac"
    asyncio.run(encode(make_tone(tmp_path / "in.wav", freq=440, seconds=3.0), src, "flac"))
    dst = tmp_path / "out.wav"
    asyncio.run(shift(src, dst, n))
    want = 440 * 2 ** (n / 12)
    cents = 1200 * math.log2(peak_hz(dst) / want)
    assert abs(cents) < 10, f"{n:+d}: off by {cents:.1f} cents"
    assert stream_info(dst)["duration"] == pytest.approx(3.0, abs=0.01)


def test_shift_refuses_zero_and_out_of_range(tmp_path):
    for bad in (0, 37, -40):
        with pytest.raises(ValueError):
            asyncio.run(shift(tmp_path / "a", tmp_path / "b", bad))

"""Runs the real separation model on a few seconds of sound. Slow: run with `pytest -m slow`."""

import asyncio
import subprocess

import pytest

from app.audio.probe import probe_duration
from app.audio.separate import separate

pytestmark = [pytest.mark.slow, pytest.mark.tools]


@pytest.mark.parametrize("quality", ["standard", "best"])
def test_real_model_produces_an_instrumental_of_the_same_length(tmp_path, quality):
    source = tmp_path / "source"  # stored without an extension, like real uploads
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=330:r=44100:d=8",
                    "-ac", "2", "-f", "mp3", str(source)], check=True)
    seen = []
    result = asyncio.run(separate(source, quality, tmp_path / "work", seen.append))
    assert result.name == "no_vocals.wav"
    assert asyncio.run(probe_duration(result)) == pytest.approx(8.0, abs=0.1)
    assert seen and seen[-1] == 1.0 and seen == sorted(seen)

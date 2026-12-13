"""Spike measurements for phase 0 (T-003, T-004). Runs inside the tools image.

usage: measure.py pitch | measure.py separate <model> <minutes>
Each call prints one JSON line per measurement.
"""
import json
import math
import resource
import subprocess
import sys
import time
from pathlib import Path

OUT = Path("/work/out")
SR = 44100


def run(cmd, stderr_path=None):
    t = time.monotonic()
    with open(stderr_path or "/dev/null", "wb") as err:
        p = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=err)
    return p.returncode, time.monotonic() - t


def make_music(path: Path, minutes: float):
    """Dense synthetic stereo signal: timing does not depend on musical content."""
    if path.exists():
        return
    secs = minutes * 60
    src = (
        f"sine=f=220:r={SR}:d={secs}[a];sine=f=277:r={SR}:d={secs}[b];"
        f"sine=f=330:r={SR}:d={secs}[c];anoisesrc=c=pink:r={SR}:d={secs}:a=0.2[n];"
        "[a][b][c][n]amix=inputs=4,tremolo=f=2:d=0.7,pan=stereo|c0=c0|c1=c0[o]"
    )
    cmd = ["ffmpeg", "-v", "error", "-y", "-filter_complex", src, "-map", "[o]",
           "-c:a", "pcm_s16le", str(path)]
    subprocess.run(cmd, check=True)


def duration(path):
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)]
    )
    return float(out)


def peak_freq(path):
    import numpy as np
    import soundfile as sf
    x, sr = sf.read(str(path))
    if x.ndim > 1:
        x = x[:, 0]
    x = x[sr: sr * 3]
    spec = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    return float(np.argmax(spec) * sr / len(x))


def pitch():
    OUT.mkdir(parents=True, exist_ok=True)
    tone = OUT / "tone.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=f=440:r={SR}:d=5",
                    "-ac", "2", str(tone)], check=True)
    for n in (-36, -12, -1, 1, 12, 36):
        dst = OUT / f"tone_{n}.wav"
        rc, _ = run(["rubberband", "-q", "-3", "-p", str(n), str(tone), str(dst)])
        want = 440 * 2 ** (n / 12)
        got = peak_freq(dst) if rc == 0 else None
        print(json.dumps({"case": "tone", "n": n, "rc": rc, "want_hz": round(want, 1),
                          "got_hz": got and round(got, 1),
                          "cents_off": got and round(1200 * math.log2(got / want), 1),
                          "dur_in": duration(tone), "dur_out": rc == 0 and duration(dst)}), flush=True)
    song = OUT / "song_4.wav"
    make_music(song, 4)
    for n in (-36, -12, 3, 12, 36):
        dst = OUT / f"song_{n}.wav"
        rc, secs = run(["rubberband", "-q", "-3", "-p", str(n), str(song), str(dst)])
        print(json.dumps({"case": "song4min", "n": n, "rc": rc, "secs": round(secs, 1),
                          "dur_in": round(duration(song), 3),
                          "dur_out": rc == 0 and round(duration(dst), 3)}), flush=True)
        dst.unlink(missing_ok=True)


def separate(model, minutes):
    OUT.mkdir(parents=True, exist_ok=True)
    song = OUT / f"song_{minutes}.wav"
    make_music(song, float(minutes))
    log = OUT / f"demucs_{model}_{minutes}.stderr"
    rc, secs = run(["python", "-m", "demucs", "-n", model, "--two-stems", "vocals", "-d", "cpu",
                    "-o", str(OUT / "sep"), str(song)], stderr_path=log)
    rss_mb = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024
    stem = OUT / "sep" / model / song.stem / "no_vocals.wav"
    print(json.dumps({"case": "separate", "model": model, "minutes": minutes, "rc": rc,
                      "secs": round(secs, 1), "max_rss_mb": round(rss_mb),
                      "dur_in": round(duration(song), 3),
                      "dur_out": stem.exists() and round(duration(stem), 3)}), flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "pitch":
        pitch()
    else:
        separate(sys.argv[2], sys.argv[3])

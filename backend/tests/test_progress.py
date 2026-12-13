import pytest

from app.audio.separate import ProgressParser

LINE = "  {pct}%|███▍      | {done}/245.7 [00:04<01:18,  2.98seconds/s]"


def bar(done):
    return LINE.format(pct=int(done / 245.7 * 100), done=done)


def test_single_model_progress():
    p = ProgressParser(1)
    assert p.feed(bar(0.0)) == 0
    assert p.feed(bar(122.85)) == pytest.approx(0.5)
    assert p.feed(bar(245.7)) == 1.0
    assert p.feed(bar(245.7)) == 1.0  # the final line is printed twice


def test_four_model_progress_spans_all_bars():
    p = ProgressParser(4)
    seen = []
    for _ in range(4):
        for done in (0.0, 122.85, 245.7):
            seen.append(p.feed(bar(done)))
    assert seen[2] == pytest.approx(0.25)
    assert seen[4] == pytest.approx(0.375)
    assert seen[-1] == 1.0
    assert seen == sorted(seen)  # never goes backwards


def test_other_output_is_ignored():
    p = ProgressParser(1)
    assert p.feed("Selected model is a bag of 4 models.") is None
    assert p.feed("Separating track /data/tracks/x/source") is None
    assert p.fraction == 0

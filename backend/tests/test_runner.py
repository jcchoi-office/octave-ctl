import asyncio
import sys
import time

import pytest

from app.audio.runner import ToolError, run

PY = sys.executable


def test_returns_stdout_when_asked():
    assert asyncio.run(run([PY, "-c", "print('hi')"], capture_stdout=True)).strip() == "hi"
    assert asyncio.run(run([PY, "-c", "print('hi')"])) == ""


def test_progress_lines_are_delivered_even_with_carriage_returns():
    lines = []
    code = "import sys; sys.stderr.write('a\\rb\\r\\nc'); sys.stderr.flush()"
    asyncio.run(run([PY, "-c", code], on_line=lines.append))
    assert lines == ["a", "b", "c"]


def test_failure_keeps_the_end_of_the_output():
    code = "import sys; [print('line', i, file=sys.stderr) for i in range(50)]; sys.exit(3)"
    with pytest.raises(ToolError) as e:
        asyncio.run(run([PY, "-c", code]))
    assert e.value.returncode == 3
    assert e.value.tail.splitlines()[-1] == "line 49"
    assert len(e.value.tail.splitlines()) == 20


def test_arguments_are_not_interpreted_by_a_shell():
    out = asyncio.run(run([PY, "-c", "import sys; print(sys.argv[1])", "a; echo b && $(x) \"q\""],
                          capture_stdout=True))
    assert out.strip() == 'a; echo b && $(x) "q"'


def test_cancelling_kills_the_child(tmp_path):
    marker = tmp_path / "alive"
    code = (
        "import time, pathlib, sys\n"
        "p = pathlib.Path(sys.argv[1])\n"
        "while True:\n"
        "    p.write_text(str(time.time()))\n"
        "    time.sleep(0.05)\n"
    )

    async def scenario():
        task = asyncio.create_task(run([PY, "-c", code, str(marker)]))
        for _ in range(100):
            if marker.exists():
                break
            await asyncio.sleep(0.05)
        assert marker.exists()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    stamp = marker.read_text()
    time.sleep(0.4)
    assert marker.read_text() == stamp  # nobody is writing any more

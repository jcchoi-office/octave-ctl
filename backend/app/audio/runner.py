"""Run an external tool as a child process.

Commands are always argument lists (never a shell string). If the calling task is
cancelled, the child is killed before the cancellation continues, so no process is
left behind.
"""

from __future__ import annotations

import asyncio
import re
from collections import deque
from collections.abc import Callable, Mapping, Sequence

_SPLIT = re.compile(rb"[\r\n]+")  # progress bars redraw with \r


class ToolError(Exception):
    """An external tool exited with a non-zero code."""

    def __init__(self, tool: str, returncode: int, tail: str):
        super().__init__(f"{tool} exited with code {returncode}")
        self.tool = tool
        self.returncode = returncode
        self.tail = tail  # last lines of its output, for the log


async def _pump(stream: asyncio.StreamReader, on_line: Callable[[str], None] | None,
                tail: deque[str]) -> None:
    pending = b""
    while True:
        chunk = await stream.read(4096)
        if not chunk:
            break
        *lines, pending = _SPLIT.split(pending + chunk)
        for raw in lines:
            _emit(raw, on_line, tail)
    _emit(pending, on_line, tail)


def _emit(raw: bytes, on_line: Callable[[str], None] | None, tail: deque[str]) -> None:
    line = raw.decode("utf-8", "replace").strip()
    if not line:
        return
    tail.append(line)
    if on_line is not None:
        on_line(line)


async def run(cmd: Sequence[str], *, on_line: Callable[[str], None] | None = None,
              env: Mapping[str, str] | None = None, capture_stdout: bool = False) -> str:
    """Run cmd to completion. Returns its stdout if capture_stdout, else ''.

    on_line receives each line the tool writes to stderr (progress output).
    Raises ToolError on a non-zero exit code.
    """
    cmd = [str(c) for c in cmd]
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE if capture_stdout else asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
        env=dict(env) if env is not None else None,
    )
    tail: deque[str] = deque(maxlen=20)
    try:
        err_task = asyncio.ensure_future(_pump(proc.stderr, on_line, tail))
        out = b""
        if capture_stdout:
            out = await proc.stdout.read()
        await err_task
        code = await proc.wait()
    finally:
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            await asyncio.shield(proc.wait())
    if code != 0:
        raise ToolError(cmd[0], code, "\n".join(tail))
    return out.decode("utf-8", "replace")

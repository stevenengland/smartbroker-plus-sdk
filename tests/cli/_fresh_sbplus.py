"""Run ``sbplus`` in a process of its own, against a loopback fake broker.

The in-process :class:`tests.cli._harness.Sbplus` puts the loggers back
after every run, but the wire dump's body limit is process-global state with
no public reset: once a trace tier lifts it, every later run in the same
process would inherit the lifted limit. A run that applies the trace tier
therefore goes through :class:`FreshSbplus`, which starts
``python -m smartbroker_plus_sdk`` as a child process, exactly as an
operator's shell does, so nothing it changes outlives it.

The same holds for a run whose stdout must be something ``CliRunner`` cannot
fake: a pipe whose reader has already gone, or a pseudo-terminal. And for a
run about colour: a Rich console settles colour as it is built, and the one
that writes JSON is built once, when the CLI is imported. The in-process
harness imports it with stdout an in-memory buffer, so that console stays
colourless for the rest of the session.

The child reaches the network through :class:`tests._loopback_broker.LoopbackBroker`.
Seed its credential with ``base_url=fresh_sbplus.base_url``, so the active
credential points the child at the loopback server and never at a real host.
"""

from __future__ import annotations

import os
import select
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import IO, Literal, Optional

from tests._colour_forcing import COLOUR_FORCING_ENV

_OPERATOR_ENV_PREFIXES = ("SMARTBROKER_", "SBP_")
_COLOUR_ENV = (*COLOUR_FORCING_ENV, "CLICOLOR_FORCE", "TTY_INTERACTIVE")
_CHILD_TIMEOUT_S = 60
_POLL_S = 0.1
_READ_SIZE = 4096

StdoutEnd = Literal["pipe", "terminal", "gone"]


class FreshSbplus:
    """Runs ``python -m smartbroker_plus_sdk *argv`` as a child process.

    Every ``SMARTBROKER_*`` and ``SBP_*`` variable of this process is
    unset in the child, ``SMARTBROKER_CACHE_DIR`` is the test's cache
    directory, ``COLUMNS`` is 300 and colour is off. Pass the variables a
    test needs through ``env``.

    Args:
        cache_dir: The directory the child reads its credential from.
        base_url: The loopback broker's origin, for seeding.
    """

    def __init__(self, cache_dir: Path, base_url: str) -> None:
        self._cache_dir = cache_dir
        self.base_url = base_url

    def __call__(
        self,
        *argv: str,
        env: Optional[Mapping[str, str]] = None,
        stdout: StdoutEnd = "pipe",
    ) -> subprocess.CompletedProcess[str]:
        """Run ``sbplus *argv`` in a fresh process and wait for it.

        Args:
            *argv: The command line after ``sbplus``.
            env: Extra environment variables for this run.
            stdout: Where the child's stdout goes. ``"pipe"`` captures it.
                ``"terminal"`` is a pseudo-terminal, POSIX only, and
                ``stdout`` is what it showed, every line ending in CR LF.
                ``"gone"`` is a pipe whose reader has already left, as
                ``| head`` leaves it once it has read enough: the child's
                first write to stdout fails, and ``stdout`` comes back
                ``None``.

        Returns:
            The exit code and the decoded stdout and stderr.
        """
        command = [sys.executable, "-m", "smartbroker_plus_sdk", *argv]
        child_env = self._child_env(env)
        if stdout == "terminal":
            return run_on_a_terminal(command, child_env)
        if stdout == "gone":
            return _with_the_reader_gone(command, child_env)
        return _run(command, child_env, subprocess.PIPE)

    def _child_env(self, env: Optional[Mapping[str, str]]) -> dict[str, str]:
        child_env = {
            key: env_value
            for key, env_value in os.environ.items()
            if not key.startswith(_OPERATOR_ENV_PREFIXES) and key not in _COLOUR_ENV
        }
        child_env.update(
            {
                "SMARTBROKER_CACHE_DIR": str(self._cache_dir),
                "COLUMNS": "300",
                "NO_COLOR": "1",
            }
        )
        child_env.update(env or {})
        return child_env


def _run(
    command: Sequence[str], child_env: Mapping[str, str], stdout: int
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        stdout=stdout,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=child_env,
        stdin=subprocess.DEVNULL,
        timeout=_CHILD_TIMEOUT_S,
        check=False,
    )


def _with_the_reader_gone(
    command: Sequence[str], child_env: Mapping[str, str]
) -> subprocess.CompletedProcess[str]:
    reading_end, writing_end = os.pipe()
    os.close(reading_end)
    try:
        return _run(command, child_env, writing_end)
    finally:
        os.close(writing_end)


def run_on_a_terminal(
    command: Sequence[str], child_env: Mapping[str, str]
) -> subprocess.CompletedProcess[str]:
    """Run ``command`` with its stdout on a pseudo-terminal, POSIX only.

    Stderr goes to a file, so a child writing more of it than a pipe holds
    never stalls while the terminal is read. The run has one deadline; past
    it the child is killed and ``subprocess.TimeoutExpired`` raised.

    Returns:
        The exit code, what the terminal showed and the decoded stderr.
    """
    import pty

    deadline = time.monotonic() + _CHILD_TIMEOUT_S
    with tempfile.TemporaryFile() as stderr_sink:
        controller, terminal_end = pty.openpty()
        try:
            child = _spawned(command, child_env, terminal_end, stderr_sink)
            with _reaped(child):
                shown = _read_until_closed(controller, deadline, command)
                returncode = child.wait(timeout=_left_until(deadline))
        finally:
            os.close(controller)
        stderr_sink.seek(0)
        stderr = _decoded(stderr_sink.read())
    return subprocess.CompletedProcess(command, returncode, shown, stderr)


def _spawned(
    command: Sequence[str],
    child_env: Mapping[str, str],
    terminal_end: int,
    stderr_sink: IO[bytes],
) -> subprocess.Popen[bytes]:
    """Start the child on ``terminal_end``, which only the child keeps open."""
    try:
        return subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=terminal_end,
            stderr=stderr_sink,
            env=child_env,
        )
    finally:
        os.close(terminal_end)


@contextmanager
def _reaped(child: subprocess.Popen[bytes]) -> Iterator[None]:
    """Kill and reap ``child`` on the way out if it is still running."""
    try:
        yield
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()


def _read_until_closed(controller: int, deadline: float, command: Sequence[str]) -> str:
    """Read the terminal while the child runs, so none of its output is lost."""
    shown = bytearray()
    while True:
        if time.monotonic() >= deadline:
            raise subprocess.TimeoutExpired(
                command, _CHILD_TIMEOUT_S, output=bytes(shown)
            )
        chunk = _next_chunk(controller)
        if chunk is None:
            return _decoded(shown)
        shown.extend(chunk)


def _left_until(deadline: float) -> float:
    return max(deadline - time.monotonic(), 0)


def _decoded(raw: bytes | bytearray) -> str:
    return bytes(raw).decode("utf-8", errors="replace")


def _next_chunk(controller: int) -> Optional[bytes]:
    """What the terminal shows next: empty while quiet, ``None`` once closed."""
    readable, _, _ = select.select([controller], [], [], _POLL_S)
    if not readable:
        return b""
    try:
        chunk = os.read(controller, _READ_SIZE)
    except OSError:
        return None
    return chunk or None

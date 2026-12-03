"""The in-process ``sbplus`` runner behind the ``tests/cli`` fixtures.

The fixtures live in ``tests/cli/conftest.py``; this module holds the
classes they hand out, so a test can import them for annotations::

    from tests.cli._harness import Sbplus  # private-import-allow: ...

Importing from ``conftest`` instead would load a second copy of it under
another module name, with exception classes of its own.
"""

from __future__ import annotations

import contextlib
import importlib
import io
import os
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO, Literal, Optional, TextIO, Union, cast

import click
import typer
import typer.testing as typer_testing
from typer.testing import CliRunner

import smartbroker_plus_sdk.__main__ as module_entry
from tests._colour_forcing import COLOUR_FORCING_ENV
from tests._logging_state import (
    LoggingState,
)

_PROG = "sbplus"
CACHE_ENV = "SMARTBROKER_CACHE_DIR"
_COLUMNS = "300"
_OPERATOR_ENV_PREFIXES = ("SMARTBROKER_", "SBP_")
_COLOUR_ENV = (*COLOUR_FORCING_ENV, "NO_COLOR", "CLICOLOR_FORCE")
SESSION_EXPIRY_LOGGER = "smartbroker_plus_sdk._auth._session_expiry"
_ORIGINAL_TEXT_STREAM = typer.get_text_stream
_ORIGINAL_INPUT_STREAM = typer_testing.make_input_stream


@dataclass(frozen=True)
class CliResult:
    """Test result with ANSI codes stripped for stable assertions."""

    exit_code: int
    output: str
    """Everything the invocation printed, stdout and stderr interleaved."""
    stderr: str
    stdout: str

    @property
    def flat(self) -> str:
        """:attr:`output` with the console's line wrapping undone."""
        return " ".join(self.output.split())

    @property
    def flat_stderr(self) -> str:
        """:attr:`stderr` with the console's line wrapping undone."""
        return " ".join(self.stderr.split())


class _TtyStream:
    """Proxy reporting a terminal while delegating everything else."""

    def __init__(self, wrapped: Any) -> None:
        self._wrapped = wrapped

    def isatty(self) -> bool:
        return True

    def __getattr__(self, name: str) -> Any:
        return getattr(self._wrapped, name)


def _exit_code(exc: SystemExit, stderr: Any) -> int:
    code = exc.code
    if code is None:
        return 0
    if isinstance(code, int):
        return code
    stderr.write(f"{code}\n")
    return 1


def _read(captured: bytes) -> str:
    """Captured bytes as the text a test compares, every line ending in LF.

    The runner's text streams end lines with ``os.linesep``, so a Windows
    run writes CRLF; Click's own result reads them back as LF too.
    """
    text = captured.decode("utf-8", errors="replace").replace("\r\n", "\n")
    return click.unstyle(text)


def _cleared_operator_env() -> dict[str, Optional[str]]:
    """Every ``SMARTBROKER_*`` / ``SBP_*`` / colour variable, unset."""
    cleared: dict[str, Optional[str]] = {
        name: None for name in os.environ if name.startswith(_OPERATOR_ENV_PREFIXES)
    }
    cleared.update({name: None for name in _COLOUR_ENV})
    return cleared


class Sbplus:
    """Runs ``python -m smartbroker_plus_sdk`` in-process with an argv.

    Each call is one process as far as the CLI can tell: fresh environment,
    fresh stdio, logging reset afterwards. The operator's exported
    ``SMARTBROKER_*`` and ``SBP_*`` variables are unset, ``COLUMNS`` is 300
    and colour is off. Pass the variables a test needs through ``env``.

    No exception raised inside a command reaches the test: the CLI's error
    handler maps every ``Exception`` to an exit code — 1 for one it does not
    know, ``UnroutedRequestError`` and a failed assertion in a route's
    ``answer=`` included — exactly as a real process would. The ``broker``
    fixture records both and fails the test at teardown, so assert on
    :attr:`CliResult.exit_code` and the output, not on ``pytest.raises``.
    An exception raised outside that handler still propagates.
    """

    def __init__(self, cache_dir: Path, logging_state: LoggingState) -> None:
        self._cache_dir = cache_dir
        self._logging_state = logging_state
        self._stdout_tty = False

    def text_stream(
        self, name: Literal["stdin", "stdout", "stderr"], *args: Any, **kwargs: Any
    ) -> Any:
        """The ``typer.get_text_stream`` stand-in, reporting a TTY on demand."""
        stream = _ORIGINAL_TEXT_STREAM(name, *args, **kwargs)
        if name == "stdout" and self._stdout_tty:
            return _TtyStream(stream)
        return stream

    def input_stream(self, input: Any, charset: str) -> BinaryIO:
        """The ``typer.testing.make_input_stream`` stand-in, admitting streams.

        Typer's runner only takes text or bytes for stdin; a binary stream
        is used as it is, so its lines can arrive while the run is going.
        """
        if isinstance(input, io.IOBase):
            return cast(BinaryIO, input)
        return _ORIGINAL_INPUT_STREAM(input, charset)

    def __call__(
        self,
        *argv: str,
        input: Union[str, io.IOBase, None] = None,
        env: Optional[Mapping[str, str]] = None,
        tty: bool = False,
        stdout_tty: bool = False,
    ) -> CliResult:
        """Run ``sbplus *argv`` and capture what it printed.

        Args:
            *argv: The command line after ``sbplus``.
            input: Text fed to stdin, one line per prompt answer, or a
                binary stream such as ``FakeBrowser.stdin()`` whose lines
                arrive while the run is in flight.
            env: Extra environment variables for this run only.
            tty: Make stdin report a terminal, which unlocks prompts and
                the interactive re-login path.
            stdout_tty: Make stdout report a terminal, so the default
                output format stays ``table`` instead of switching to JSON.

        Returns:
            Exit code and ANSI-free stdout, stderr and their interleaving.
        """
        run_env = _cleared_operator_env()
        run_env.update({CACHE_ENV: str(self._cache_dir), "COLUMNS": _COLUMNS})
        run_env.update(env or {})
        saved_argv, saved_hook = sys.argv, sys.excepthook
        self._stdout_tty = stdout_tty
        try:
            with CliRunner().isolation(input=cast(Any, input), env=run_env) as streams:
                exit_code = self._run(argv, tty)
                sys.stdout.flush()
                sys.stderr.flush()
                stdout, stderr, output = (s.getvalue() for s in streams)
        finally:
            self._restore(saved_argv, saved_hook)
        return CliResult(exit_code, _read(output), _read(stderr), _read(stdout))

    def _restore(self, saved_argv: list[str], saved_hook: Any) -> None:
        sys.argv = saved_argv
        sys.excepthook = saved_hook
        self._stdout_tty = False
        self._logging_state.restore()

    def _run(self, argv: Sequence[str], tty: bool) -> int:
        sys.argv = [_PROG, *argv]
        if tty:
            sys.stdin = cast(TextIO, _TtyStream(sys.stdin))
        try:
            module_entry.main()
        except SystemExit as exc:
            return _exit_code(exc, sys.stderr)
        return 0


def _import_the_cli_outside_any_run() -> None:
    """Run ``sbplus --version`` once, as this module is imported.

    The entry point imports the command tree lazily, and some CLI modules
    build a Rich console at import. A console fixes its size from
    ``COLUMNS`` and ``LINES`` when it is built, so one first built inside a
    run would keep that run's width for the rest of the session and ignore
    any later run's ``env``. Here both are unset, and each run sets its own.
    So is ``TERMINAL_WIDTH``, which Typer's help renderer reads once, as it
    is first imported, as a cap on the help width that no run's ``COLUMNS``
    could lift; it is imported here so that read happens without it.
    """
    import_env = _cleared_operator_env()
    import_env.update({"COLUMNS": None, "LINES": None, "TERMINAL_WIDTH": None})
    saved_argv = sys.argv
    sys.argv = [_PROG, "--version"]
    try:
        with CliRunner().isolation(env=import_env), contextlib.suppress(SystemExit):
            importlib.import_module("typer.rich_utils")
            module_entry.main()
    finally:
        sys.argv = saved_argv


_import_the_cli_outside_any_run()

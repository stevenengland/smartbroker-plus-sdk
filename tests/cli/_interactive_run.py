"""Run a command on an interactive terminal, where re-login may open a browser.

The login's manual-entry helper runs on a thread of its own. Each run lets the
threads it started finish before the test ends, so none wakes after ``sleep``
is unstubbed.
"""

from __future__ import annotations

import threading

from tests.cli._harness import (
    CliResult,
    Sbplus,
)

_THREAD_GRACE = 2.0


def run_interactive(sbplus: Sbplus, *argv: str) -> CliResult:
    """Run ``sbplus`` on a terminal and join the threads the run started.

    Args:
        sbplus: The CLI harness.
        *argv: The command line.

    Returns:
        The run's result.
    """
    before = set(threading.enumerate())
    try:
        return sbplus(*argv, tty=True)
    finally:
        for thread in set(threading.enumerate()) - before:
            thread.join(_THREAD_GRACE)

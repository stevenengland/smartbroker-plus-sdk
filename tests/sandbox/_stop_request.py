"""Deferred handling of the signals that end a capture run from outside."""

from __future__ import annotations

import signal
import sys
from typing import Optional

# ``kill`` and a closed terminal. Windows has no SIGHUP.
_TERMINATION_SIGNALS = ("SIGTERM", "SIGHUP")
_SIGNAL_EXIT_BASE = 128


def _termination_signums() -> list[int]:
    """The termination signals this platform has."""
    present = (getattr(signal, name, None) for name in _TERMINATION_SIGNALS)
    return [signum for signum in present if signum is not None]


class StopRequest:
    """A SIGTERM or SIGHUP that the capture run honours at a safe point.

    Left at their defaults, both signals end the process without running a
    single ``finally``, so placed orders are never cancelled and the raw
    response directory stays on disk. Raising from the handler instead
    would unwind from wherever the signal lands: between a placement and
    its registration with the cleanup registry, between a filling BUY and
    the SELL that closes it, or halfway through the order teardown or the
    directory removal. The handler therefore only records the first
    signal. The run calls :meth:`raise_if_requested` between complete
    order flows, and the entry point turns a signal that arrived after the
    last of those into the exit status with :meth:`exit_status`. Ctrl-C and
    SIGKILL remain the way to stop at once.

    On Windows only SIGTERM exists, and Windows ends a process from outside
    without delivering it, so there the handler changes nothing in practice.
    """

    def __init__(self) -> None:
        self.signum: Optional[int] = None

    def arm(self) -> None:
        """Install the handler for every termination signal not ignored.

        A signal the run was started with ignored, as ``nohup`` does for
        SIGHUP, stays ignored.
        """
        for signum in _termination_signums():
            if signal.getsignal(signum) is not signal.SIG_IGN:
                signal.signal(signum, self.handle)

    def handle(self, signum: int, _frame: object) -> None:
        """Signal handler: remember the first termination signal."""
        if self.signum is None:
            self.signum = signum

    def raise_if_requested(self) -> None:
        """Stop the run here if a termination signal has arrived.

        Raises:
            SystemExit: With the shell's ``128 + signum`` status, which
                unwinds through every cleanup on its way out.
        """
        if self.signum is not None:
            sys.exit(_SIGNAL_EXIT_BASE + self.signum)

    def exit_status(self, run_status: int) -> int:
        """The process exit status once the run has returned ``run_status``."""
        if self.signum is None:
            return run_status
        return _SIGNAL_EXIT_BASE + self.signum

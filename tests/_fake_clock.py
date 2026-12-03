"""A monotonic clock that only moves when a sleep or the test moves it.

Installed over the stdlib ``time.monotonic`` and ``time.sleep``, it turns
every wait read off the module at call time into virtual time: a sleep
advances the clock by what it asked for and returns at once, so a ten-second
offer delay or a five-minute deadline costs no wall-clock time. Real time
never leaks in, so nothing becomes due merely because the machine was slow.

What it reaches is exactly what looks the clock up as ``time.monotonic`` /
``time.sleep``. ``threading`` and ``socketserver`` bound ``monotonic`` when
they were imported, so lock and condition timeouts, the callback listener's
``select`` slice and pytest-timeout keep running on the real clock: a loop
that waits in ``select`` between clock reads still waits in real time, and a
virtual deadline only passes when something advances the clock.

:meth:`FakeClock.stop_at` holds the clock back: a sleep that would carry it
past the mark waits, for real and without spinning, until the test ends. The
mark starts an hour out, so a loop sleeping towards a wake time nothing
reaches parks there instead of racing the clock forward forever.
"""

from __future__ import annotations

import threading
import time

_HORIZON = 3600.0

REAL_SLEEP = time.sleep
"""The stdlib ``time.sleep``, captured as the suite is collected, before any stub."""


class FakeClock:
    """Virtual ``time.monotonic`` / ``time.sleep`` for one test.

    Attributes:
        start: The reading the clock started at.
    """

    def __init__(self, start: float) -> None:
        self.start = start
        self._now = start
        self._stop = start + _HORIZON
        self._released = False
        self._changed = threading.Condition()

    @property
    def elapsed(self) -> float:
        """Virtual seconds since the clock started."""
        with self._changed:
            return self._now - self.start

    def has_passed(self, seconds: float) -> bool:
        """Whether ``seconds`` have passed since the start, judged as a deadline is.

        Code under test sets a deadline as ``monotonic() + seconds`` and waits
        until the reading reaches it, so the readings are compared the same
        way. :attr:`elapsed` subtracts instead, and where ``start + seconds``
        rounds down it reads a few ulps short of a deadline that was met.
        """
        with self._changed:
            return self._now >= self.start + seconds

    def monotonic(self) -> float:
        """The ``time.monotonic`` stand-in: the current virtual reading."""
        with self._changed:
            return self._now

    def sleep(self, seconds: float) -> None:
        """The ``time.sleep`` stand-in: advance by ``seconds`` and return.

        A sleep that would pass the :meth:`stop_at` mark waits until
        :meth:`release`; once released, sleeps are real again.
        """
        with self._changed:
            target = self._now + max(seconds, 0)
            self._changed.wait_for(lambda: self._released or target <= self._stop)
            if not self._released:
                self._now = max(self._now, target)
                self._changed.notify_all()
                return
        REAL_SLEEP(seconds)

    def advance(self, seconds: float) -> None:
        """Move the clock forward by ``seconds``, as if that much time passed."""
        with self._changed:
            self._now += seconds
            self._changed.notify_all()

    def stop_at(self, elapsed: float) -> None:
        """Let sleeps carry the clock no further than ``elapsed`` seconds.

        :meth:`advance` is not held back by the mark.
        """
        with self._changed:
            self._stop = self.start + elapsed
            self._changed.notify_all()

    def release(self) -> None:
        """Let every waiting sleep go; the fixture calls it at teardown."""
        with self._changed:
            self._released = True
            self._changed.notify_all()

"""The near-end warning keeps working in a child forked while it was being limited."""

import subprocess
import sys

import pytest

# A thread is stopped inside the warning's limit and released shortly after
# the process calls fork; the child reseeds a client whose session ends within
# seven days, a day after the thread's. The parent exits 0 once the child
# finishes cleanly, and otherwise says on stderr what became of it.
_FORK_PROBE = """
import logging
import os
import sys
import threading
import time
import warnings

import httpx

from smartbroker_plus_sdk import SmartbrokerClient

_LIMITER = "smartbroker_plus_sdk._auth._session_expiry"


def reseed(days_left):
    client = SmartbrokerClient(
        base_url="https://api.example.com",
        token_url="https://auth.example.com/token",
        client_id="client-id-value",
        # No proxy lookup: on macOS it goes through CoreFoundation, which a
        # forked child of a threaded process must not call.
        httpx_client=httpx.Client(trust_env=False),
    )
    client.set_credentials(
        "access-value",
        "refresh-value",
        expires_in=180,
        refresh_expires_at=time.time() + days_left * 24 * 60 * 60,
    )


class DescriptorHandler(logging.Handler):
    # Straight to the descriptor: a fork that lands while the thread writes
    # its notice to the buffered sys.stderr hands the child that stream's
    # lock held, and the child would hang on the stream, not on the warning.
    def emit(self, record):
        os.write(2, (self.format(record) + os.linesep).encode())


logging.getLogger().addHandler(DescriptorHandler())
real_monotonic = time.monotonic
inside = threading.Event()
release = threading.Event()


def monotonic_that_stops_inside_the_limit():
    if sys._getframe(1).f_globals["__name__"] == _LIMITER and not inside.is_set():
        inside.set()
        release.wait()
    return real_monotonic()


time.monotonic = monotonic_that_stops_inside_the_limit
holder = threading.Thread(target=reseed, args=(5,))
holder.start()
inside.wait()

threading.Timer(0.2, release.set).start()
warnings.simplefilter("ignore", DeprecationWarning)
pid = os.fork()
if pid == 0:
    reseed(6)
    os._exit(0)

holder.join()
deadline = real_monotonic() + 2
while real_monotonic() < deadline:
    finished, status = os.waitpid(pid, os.WNOHANG)
    if finished == pid and status == 0:
        sys.exit(0)
    if finished == pid:
        sys.exit(f"the forked child ended with wait status {status}")
    time.sleep(0.01)
os.kill(pid, 9)
os.waitpid(pid, 0)
sys.exit("the forked child blocked on the warning")
"""


@pytest.mark.skipif(sys.platform == "win32", reason="os.fork is POSIX-only")
def test_a_child_forked_while_the_warning_is_limited_still_warns() -> None:
    # given — a fresh interpreter, so the fork copies no test-suite threads
    # when
    result = subprocess.run(
        [sys.executable, "-c", _FORK_PROBE],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )

    # then — the child finished and logged the notice for its own end date
    assert result.returncode == 0, result.stderr
    assert result.stderr.count("the session ends on") == 2, result.stderr

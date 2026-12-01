"""A browser that completes the CLI's OAuth login without a human.

``sbplus auth login`` binds a loopback callback listener, calls the stdlib
``webbrowser.open`` with the authorization URL, and only *then* starts
serving the listener. :class:`FakeBrowser` stands in for ``webbrowser.open``:
it reads ``redirect_uri`` and ``state`` off the authorization URL and
performs the callback GET the authorization server would redirect to. The
GET runs on a thread, because the listener serves only after ``open``
returns — a synchronous request from inside ``open`` would deadlock.

The listener port must be one nothing else holds, so tests pass
``--redirect-uri`` :attr:`FakeBrowser.redirect_uri`, a loopback URI on a
port :func:`reserve_port` picked.

A callback that never arrives leaves the CLI waiting out its five-minute
timeout; use :meth:`FakeBrowser.never_arrive` only where something else
resolves the flow first, or hand it steps that move the ``clock`` fixture
past the deadline while the CLI waits.

A test that must listen on an environment's registered port calls
:func:`require_free_port` first, and :func:`hold_port` occupies one on
purpose.

The manual paste path (``auth login --manual``) reads the callback URL from
stdin, and that URL carries a ``state`` generated inside the run. Pass
:meth:`FakeBrowser.stdin` as the run's ``input``: it answers the earlier
prompts from a script and then, once the CLI has opened the authorization
URL, "pastes" the callback for it instead of calling the listener back.
With ``paste=False`` and ``prompt_first`` it calls the listener back as
usual, but only once the CLI reads the stream past its answers, so the
callback lands while the paste prompt is waiting rather than before the
prompt worker has looked at the flow.
"""

from __future__ import annotations

import io
import os
import socket
import struct
import sys
import threading
from contextlib import contextmanager
from http.client import HTTPConnection, HTTPResponse
from typing import TYPE_CHECKING, Callable, Iterator, NamedTuple, Optional
from urllib.parse import ParseResult, parse_qs, urlencode, urlparse

import pytest

if TYPE_CHECKING:
    from _typeshed import (  # private-import-allow: stdlib stub type, typing only
        WriteableBuffer,
    )

_CALLBACK_TIMEOUT = 5.0
_NOT_FOUND = 404
_PROBE_PATH = "/favicon.ico"
_PROBES_PER_STEP = 2
_TRICKLE_INTERVAL = 0.1
_TRICKLE_HEAD = b"GET /callback?"
_EMPTY_LINE = b"\n"
_LOOPBACK = "127.0.0.1"
_LOCALHOST = "localhost"
# ``SO_LINGER`` on, with a zero timeout; Windows declares its fields u_short.
_RESET_ON_CLOSE = struct.pack("HH" if sys.platform == "win32" else "ii", 1, 0)


class _EarlyRequest(NamedTuple):
    """A request the browser sends the listener before the callback.

    Attributes:
        path: The request target for the callback's URL, or ``None`` for a
            bare probe that connects and closes without sending a request.
        authority: The ``Host`` to send; ``None`` for the callback's own.
        reset: Tear the connection down with a TCP reset once sent.
    """

    path: Optional[Callable[[ParseResult], str]]
    authority: Optional[str] = None
    reset: bool = False


def reserve_port() -> int:
    """Return a loopback TCP port that was free a moment ago."""
    with socket.socket() as probe_socket:
        probe_socket.bind(("127.0.0.1", 0))
        return int(probe_socket.getsockname()[1])


def port_is_free(port: int) -> bool:
    """Whether nothing else holds loopback ``port``.

    For tests that must listen on an environment's registered port, which
    a developer machine may already hold. On POSIX ``SO_REUSEADDR``
    matches the CLI's listener, so connections lingering in ``TIME_WAIT``
    do not count. On Windows the same option would let the probe bind a
    port another process is listening on, so the probe asks for exclusive
    use instead.
    """
    with _exclusive_socket() as probe_socket:
        try:
            probe_socket.bind((_LOOPBACK, port))
        except OSError:
            return False
        return True


def require_free_port(port: int) -> None:
    """Fail under ``CI``, skip elsewhere, when loopback ``port`` is held.

    A CI runner has nothing on an environment's registered port, so a held
    one there is a defect to report; a developer machine may run anything.
    """
    if port_is_free(port):
        return
    reason = f"loopback port {port} is held by another process"
    if os.environ.get("CI"):
        pytest.fail(reason)
    pytest.skip(reason)


@contextmanager
def hold_port(port: int, *, exclusive: bool = True) -> Iterator[None]:
    """Keep loopback ``port`` listening, so the CLI's listener cannot bind it.

    A port another process already holds is left to that process: either
    way the port is unavailable for the duration of the block.

    ``exclusive=False`` holds it the way an ordinary ``HTTPServer`` does,
    with ``SO_REUSEADDR`` and nothing more. On Windows that is the holder
    which does not stop a second ``SO_REUSEADDR`` socket from binding.
    """
    with _exclusive_socket() if exclusive else _shared_socket() as holder:
        try:
            holder.bind((_LOOPBACK, port))
        except OSError:
            yield
            return
        holder.listen()
        yield


def _exclusive_socket() -> socket.socket:
    """A TCP socket that shares its port with nobody else's listener."""
    new_socket = socket.socket()
    if sys.platform == "win32":
        new_socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    else:
        new_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    return new_socket


def _shared_socket() -> socket.socket:
    """A TCP socket set up as ``HTTPServer`` sets up its own."""
    new_socket = socket.socket()
    new_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    return new_socket


class ScriptedStdin(io.RawIOBase):
    """A stdin whose later lines arrive while the run is in flight.

    Reads return what has been fed so far and block until more arrives;
    the first read that finds nothing left sets :meth:`wait_until_drained`
    free. A read that waits ``_CALLBACK_TIMEOUT`` without input answers one empty
    line, and the next read waits afresh. Once :meth:`release` has been
    called every read on an exhausted stream answers an empty line at
    once, which lets a prompt still waiting on a daemon worker take its
    default and finish.
    """

    def __init__(self, answers: str) -> None:
        super().__init__()
        self._pending = bytearray(answers.encode("utf-8"))
        self._arrived = threading.Condition()
        self._released = False
        self._drained = threading.Event()

    def readable(self) -> bool:
        """Report a readable stream, as ``io.TextIOWrapper`` requires."""
        return True

    def feed(self, line: str) -> None:
        """Make ``line`` the next line a read returns."""
        with self._arrived:
            self._pending.extend(f"{line}\n".encode("utf-8"))
            self._arrived.notify_all()

    def wait_until_drained(self, timeout: float) -> bool:
        """Wait until a read has found the stream exhausted; ``False`` on timeout."""
        return self._drained.wait(timeout)

    def release(self) -> None:
        """Stop blocking: from now on an exhausted stream reads empty lines."""
        with self._arrived:
            self._released = True
            self._arrived.notify_all()

    def readinto(self, buffer: "WriteableBuffer") -> int:
        """Fill ``buffer`` with what has arrived, waiting for at least a byte."""
        target = memoryview(buffer).cast("B")
        if not len(target):
            return 0
        with self._arrived:
            if not self._pending:
                self._drained.set()
            self._arrived.wait_for(
                lambda: bool(self._pending) or self._released, _CALLBACK_TIMEOUT
            )
            chunk = bytes(self._pending[: len(target)]) or _EMPTY_LINE
            self._pending = self._pending[len(chunk) :]
        return io.BytesIO(chunk).readinto(target)


class FakeBrowser:
    """Stands in for ``webbrowser.open`` and delivers the OAuth callback.

    By default every opened authorization URL is answered with
    ``?code=<code>&state=<the advertised state>``. The behaviour setters
    change what the *next* callback carries.

    Attributes:
        redirect_uri: Loopback URI on a reserved port, for ``--redirect-uri``.
        code: The authorization code the callback carries.
        opened: Every URL ``webbrowser.open`` received, in order.
        statuses: The HTTP status the listener answered each request with,
            stray GETs included, in the order they were sent; ``0`` when
            the connection failed.
        pages: The body the listener answered each of those requests with,
            in the same order; ``""`` when the connection failed.
    """

    def __init__(self) -> None:
        self.redirect_uri = f"http://127.0.0.1:{reserve_port()}/callback"
        self.code = "fake-authorization-code"
        self.opened: list[str] = []
        self.statuses: list[int] = []
        self.pages: list[str] = []
        self._state_override: Optional[str] = None
        self._error: Optional[str] = None
        self._deliver = True
        self._while_waiting: tuple[Callable[[], None], ...] = ()
        self._before_callback: tuple[Callable[[], None], ...] = ()
        self._mid_callback: tuple[Callable[[], None], ...] = ()
        self._host_header: Optional[str] = None
        self._early: list[_EarlyRequest] = []
        self._silent: list[socket.socket] = []
        self.trickles_cut: list[bool] = []
        self._paste_into: Optional[ScriptedStdin] = None
        self._prompt_first: Optional[ScriptedStdin] = None
        self._streams: list[ScriptedStdin] = []
        self._threads: list[threading.Thread] = []

    def wrong_state(self, state: str = "not-the-advertised-state") -> None:
        """Make the callback carry a ``state`` the CLI never advertised."""
        self._state_override = state

    def error(self, error: str = "access_denied") -> None:
        """Make the callback report ``error=<error>`` instead of a code.

        The callback still carries the state, as RFC 6749 section 4.1.2.1
        requires of an authorization server that received one; combine
        with :meth:`wrong_state` for an error that answers another run.
        """
        self._error = error

    def never_arrive(self, *while_waiting: Callable[[], None]) -> None:
        """Open the URL but never call back; optionally act while the CLI waits.

        Before each step the browser sends the listener two stray GETs of
        ``/favicon.ico``. The listener answers a request only from inside its
        wait loop, and reads its clock between two requests, so two answered
        404s prove the CLI had started waiting and, after the previous step,
        read its clock and kept waiting. A step is skipped once a probe goes
        unanswered. Every probe lands in :attr:`statuses`.

        Args:
            *while_waiting: Callables run in order on the browser's thread,
                typically ``lambda: clock.advance(seconds)``.
        """
        self._deliver = False
        self._while_waiting = while_waiting

    def before_callback(self, *steps: Callable[[], None]) -> None:
        """Run ``steps`` on the browser's thread just before it calls back.

        The CLI is already waiting on its listener, so a step lands between
        everything the login did before opening the browser and everything
        it does with the code, as another process acting meanwhile would.
        """
        self._before_callback = steps

    def mid_callback(self, *steps: Callable[[], None]) -> None:
        """Run ``steps`` on the browser's thread halfway through sending the callback.

        The request line goes out first and the headers only after the
        steps, so the listener is already reading the callback while they
        run, as it would be reading one from a slow connection.
        """
        self._mid_callback = steps

    def forge_host(self, authority: str) -> None:
        """Send the callback under ``Host: <authority>``, as a forwarder would.

        The request still reaches the listener's own port; only the
        authority the browser believes it is talking to changes.
        """
        self._host_header = authority

    def stray_first(self, path: Optional[str] = None) -> None:
        """Hit the listener before the callback: ``GET path``, or a bare probe.

        ``path=None`` opens and closes a connection without sending a
        request, as a port forwarder checking the port does. Call it again
        to queue several; they share :meth:`forge_first`'s queue, sent in
        order.
        """
        self._early.append(_EarlyRequest(None if path is None else lambda _: path))

    def forge_first(
        self,
        query: Callable[[str], str],
        *,
        authority: Optional[str] = None,
        reset: bool = False,
    ) -> None:
        """Request the callback with ``query`` before the browser does.

        Stands in for a page open in the same browser that requests the
        loopback callback on its own: it chooses every parameter, but it
        cannot know the state the CLI advertised. Each request goes to the
        redirect URI's path on the listener's own port, under the advertised
        authority, or under ``authority`` as a page reached through DNS
        rebinding would send it. Call it again to queue more; forgeries and
        :meth:`stray_first` requests share one queue, sent in order before
        the callback, or before the first probe when it never arrives. Each
        lands in :attr:`statuses`.

        ``query`` is given the state the CLI advertised and returns the raw
        query string, so a test can pair that state with others as a page
        could only do if the authorization server had echoed it. With
        ``reset`` the request is sent and the connection torn down with a
        TCP reset before any answer is read; it lands in no attribute.
        """

        def path(target: ParseResult) -> str:
            advertised = parse_qs(target.query).get("state", [""])[0]
            forged = query(advertised)
            return f"{target.path}?{forged}" if forged else target.path

        self._early.append(_EarlyRequest(path, authority, reset))

    def connect_silently(self) -> None:
        """Open a connection to the listener and never send a byte on it.

        A step for :meth:`never_arrive` or :meth:`before_callback`: it
        returns at once and the connection stays open, idle, until
        :meth:`join`, as a page holding a socket to the callback port would
        keep it. Dials :attr:`redirect_uri`.
        """
        target = urlparse(self.redirect_uri)
        address = (_dialled_host(target.hostname), target.port)
        self._silent.append(socket.create_connection(address, _CALLBACK_TIMEOUT))

    def trickle(self) -> None:
        """Start a request to the listener and send the rest a byte at a time.

        A step for :meth:`never_arrive` or :meth:`before_callback`: it
        returns at once while a thread keeps the request incomplete, one
        byte every ``_TRICKLE_INTERVAL`` of real time, for up to
        ``_CALLBACK_TIMEOUT``. Whether the listener closed the connection
        before then lands in :attr:`trickles_cut`.
        """
        target = urlparse(self.redirect_uri)
        address = (_dialled_host(target.hostname), target.port)
        connection = socket.create_connection(address, _CALLBACK_TIMEOUT)
        connection.sendall(_TRICKLE_HEAD)
        worker = threading.Thread(
            target=self._keep_trickling, args=(connection,), daemon=True
        )
        self._threads.append(worker)
        worker.start()

    def _keep_trickling(self, connection: socket.socket) -> None:
        connection.settimeout(_TRICKLE_INTERVAL)
        with connection:
            sends = int(_CALLBACK_TIMEOUT / _TRICKLE_INTERVAL)
            cut = any(_listener_closed(connection) for _ in range(sends))
        self.trickles_cut.append(cut)

    def stdin(
        self, answers: str = "", *, paste: bool = True, prompt_first: bool = False
    ) -> ScriptedStdin:
        """A stdin for the run: ``answers`` first, then the pasted callback.

        With ``paste`` the browser stops calling the listener back and
        instead feeds the callback URL for each opened authorization URL
        into this stream, as a user copying it from the address bar does.
        Without it the browser calls back as usual and the stream simply
        blocks after ``answers``, like a user who never answers. Either
        way the stream is released when the fixture tears down.

        ``prompt_first`` holds that callback until the CLI reads the stream
        past ``answers`` — the paste prompt is up — so the callback cannot
        resolve the flow before the prompt worker has started. A run that
        never prompts sends it after ``_CALLBACK_TIMEOUT`` instead.

        Args:
            answers: Lines for the prompts before the paste, ``\n``-joined.
            paste: Paste the callback URL instead of delivering it.
            prompt_first: Without ``paste``, deliver only once prompted.

        Returns:
            The stream to pass as ``sbplus(..., input=...)``.
        """
        stream = ScriptedStdin(answers)
        self._streams.append(stream)
        if paste:
            self._paste_into = stream
        elif prompt_first:
            self._prompt_first = stream
        return stream

    def authorize_params(self, index: int = -1) -> dict[str, str]:
        """The query of an opened authorization URL, single-valued."""
        query = parse_qs(urlparse(self.opened[index]).query)
        return {name: values[0] for name, values in query.items()}

    def navigate(self, url: str) -> bool:
        """Visit ``url`` as ``webbrowser.open`` would; always reports success."""
        self.opened.append(url)
        if self._paste_into is not None:
            self._paste_into.feed(self._callback_for(url))
            return True
        if self._deliver:
            self._start(self._call_back, self._callback_for(url))
        elif self._while_waiting:
            self._start(self._wait_alongside, self._callback_for(url))
        return True

    def join(self) -> None:
        """Wait for every callback in flight and release every stdin stream.

        The fixture calls it at teardown.
        """
        for worker in self._threads:
            worker.join(_CALLBACK_TIMEOUT)
        for silent in self._silent:
            silent.close()
        for stream in self._streams:
            stream.release()

    def _callback_for(self, url: str) -> str:
        query = parse_qs(urlparse(url).query)
        redirect_uri = query["redirect_uri"][0]
        state = self._state_override or query.get("state", [""])[0]
        if self._error is None:
            params = {"code": self.code, "state": state}
        else:
            params = {"error": self._error, "state": state}
        return f"{redirect_uri}?{urlencode(params)}"

    def _start(self, target: Callable[[str], None], callback_url: str) -> None:
        worker = threading.Thread(target=target, args=(callback_url,), daemon=True)
        self._threads.append(worker)
        worker.start()

    def _wait_alongside(self, callback_url: str) -> None:
        target = urlparse(callback_url)
        host = _dialled_host(target.hostname)
        self._send_early(target)
        for step in self._while_waiting:
            for _ in range(_PROBES_PER_STEP):
                self._get(host, target.port, _PROBE_PATH, target.netloc)
                if self.statuses[-1] != _NOT_FOUND:
                    return
            step()

    def _call_back(self, callback_url: str) -> None:
        """Send any stray requests, then GET the callback, never via a proxy."""
        for step in self._before_callback:
            step()
        target = urlparse(callback_url)
        host = _dialled_host(target.hostname)
        self._send_early(target)
        if self._prompt_first is not None:
            self._prompt_first.wait_until_drained(_CALLBACK_TIMEOUT)
        callback = f"{target.path}?{target.query}"
        authority = self._host_header or target.netloc
        if self._mid_callback:
            self._get_in_two_parts(host, target.port, callback, authority)
        else:
            self._get(host, target.port, callback, authority)

    def _get_in_two_parts(
        self, host: str, port: Optional[int], path: str, authority: str
    ) -> None:
        with socket.create_connection((host, port), _CALLBACK_TIMEOUT) as connection:
            connection.sendall(f"GET {path} HTTP/1.1\r\n".encode("ascii"))
            for step in self._mid_callback:
                step()
            connection.sendall(f"Host: {authority}\r\n\r\n".encode("ascii"))
            response = HTTPResponse(connection, method="GET")
            response.begin()
            self.statuses.append(response.status)
            self.pages.append(response.read().decode("utf-8"))

    def _send_early(self, target: ParseResult) -> None:
        host = _dialled_host(target.hostname)
        for request in self._early:
            if request.path is None:
                socket.create_connection((host, target.port), _CALLBACK_TIMEOUT).close()
                continue
            path = request.path(target)
            authority = request.authority or target.netloc
            if request.reset:
                _reset_after_sending(host, target.port, path, authority)
            else:
                self._get(host, target.port, path, authority)

    def _get(self, host: str, port: Optional[int], path: str, authority: str) -> None:
        connection = HTTPConnection(host, port, timeout=_CALLBACK_TIMEOUT)
        try:
            connection.putrequest("GET", path, skip_host=True)
            connection.putheader("Host", authority)
            connection.endheaders()
            response = connection.getresponse()
            self.statuses.append(response.status)
            self.pages.append(response.read().decode("utf-8"))
        except OSError:
            self.statuses.append(0)
            self.pages.append("")
        finally:
            connection.close()


def _reset_after_sending(
    host: str, port: Optional[int], path: str, authority: str
) -> None:
    """Send ``GET path`` and close with a TCP reset before reading the answer."""
    request = f"GET {path} HTTP/1.1\r\nHost: {authority}\r\n\r\n"
    with socket.create_connection((host, port), _CALLBACK_TIMEOUT) as connection:
        connection.sendall(request.encode("ascii"))
        connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, _RESET_ON_CLOSE)


def _listener_closed(connection: socket.socket) -> bool:
    """Send one more byte; whether the listener has closed ``connection``."""
    try:
        connection.sendall(b"a")
        return connection.recv(1) == b""
    except socket.timeout:
        return False
    except OSError:
        return True


def _dialled_host(hostname: Optional[str]) -> str:
    """The address to dial for a callback ``hostname``.

    ``localhost`` is dialled as ``127.0.0.1``, the address the CLI's IPv4
    listener binds it to, while the ``Host`` header still names the
    authority the browser was sent to. Dialling the name could try ``::1``
    first, which nothing listens on.
    """
    host = hostname or _LOOPBACK
    if host == _LOCALHOST:
        return _LOOPBACK
    return host

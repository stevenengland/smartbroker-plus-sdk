"""An in-memory Smartbroker+ estate behind ``httpx.MockTransport``.

``FakeBroker`` is the network boundary the CLI and SDK tests talk to. It is a
plain ``httpx.MockTransport`` handler: every request is recorded, answered by
the first matching route, or refused. A request nothing answers is a test bug,
never a silent 404, so the broker *fails closed* — it raises
:class:`UnroutedRequestError` into the caller and remembers the request in
:attr:`FakeBroker.unrouted`. An ``answer=`` callable that raises — a failed
assertion inside it, a bug in the fake — is remembered the same way, in
:attr:`FakeBroker.errors`. The ``broker`` fixture calls
:meth:`FakeBroker.verify` at teardown, so code that swallows exceptions
(the CLI's error handler turns every one into an exit code) cannot hide a
stray call or a broken answer.

Two ways to install it:

* CLI tests use the ``broker`` fixture of ``tests/cli/conftest.py``, which
  stubs the third-party ``httpx.HTTPTransport`` constructor so the CLI's own
  ``httpx.Client`` ends at this handler.
* SDK tests build a signed-in client over it with ``wire_client`` /
  ``async_wire_client`` of ``tests/_public_client.py``, or with the
  flavour-generic builders of ``tests/transport/_wire.py``.

The OAuth server is built in
(:class:`tests._fake_authorization_server.FakeAuthorizationServer`, reachable
as ``broker.oauth``): any ``POST …/protocol/openid-connect/token`` and
``POST …/protocol/openid-connect/logout`` is answered on every host, so a
refresh or a login needs no route of its own. A route registered with
:meth:`FakeBroker.on` is consulted first and therefore overrides it.

Wire bodies come from the vendor's shapes; reuse ``tests/_wire_shapes.py``,
``tests/_order_fixtures.py`` and ``docs/api_official/captured_responses/``
rather than inventing them.
"""

from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional, Sequence

import httpx

from tests._fake_authorization_server import (
    FakeAuthorizationServer,
)

Answer = Callable[[httpx.Request], httpx.Response]
"""A callable that answers one request, for responses a route cannot state."""

Envelope = Callable[[list[Any], int], Any]
"""Builds a page body from the page's items and the collection's size."""

_UNSET: Any = object()
_PLACEHOLDER = re.compile(r"\{[A-Za-z_][A-Za-z0-9_]*\}")

B2B = "/b2b/api/v1"
"""Path prefix of every Smartbroker+ B2B resource."""

REQUEST_CAP = 50
"""Pages a :meth:`FakeBroker.paged` route serves before it fails the walk."""


class UnroutedRequestError(AssertionError):
    """Raised into the caller for a request no route answers."""


def _path_pattern(path: str) -> re.Pattern[str]:
    """Compile ``/a/{id}/b`` into a full-match pattern, ``{id}`` one segment."""
    pieces: list[str] = []
    cursor = 0
    for match in _PLACEHOLDER.finditer(path):
        pieces.append(re.escape(path[cursor : match.start()]))
        pieces.append("[^/]+")
        cursor = match.end()
    pieces.append(re.escape(path[cursor:]))
    return re.compile("".join(pieces))


@dataclass
class Route:
    """One registered answer, matched by method, path and optionally host.

    Built by :meth:`FakeBroker.on`; tests read :attr:`requests` and
    :attr:`hits` to assert on what reached it.
    """

    method: str
    pattern: re.Pattern[str]
    host: Optional[str]
    answer: Answer
    times: Optional[int]
    requests: list[httpx.Request] = field(default_factory=list)

    @property
    def hits(self) -> int:
        """How many requests this route has answered."""
        return len(self.requests)

    @property
    def exhausted(self) -> bool:
        """True once a ``times``-limited route has answered its quota."""
        return self.times is not None and self.hits >= self.times

    @property
    def offsets(self) -> list[int]:
        """The ``pageOffset`` of every request that reached a paged route."""
        return [int(request.url.params["pageOffset"]) for request in self.requests]

    def matches(self, request: httpx.Request) -> bool:
        """Whether this route answers ``request``."""
        if self.exhausted or request.method != self.method:
            return False
        if self.host is not None and request.url.host != self.host:
            return False
        return self.pattern.fullmatch(request.url.path) is not None


def _static_answer(
    status: int,
    json_body: Any,
    content: Optional[bytes],
    headers: Optional[Mapping[str, str]],
    raises: Optional[BaseException],
) -> Answer:
    def _answer(request: httpx.Request) -> httpx.Response:
        if raises is not None:
            raise raises
        if json_body is not _UNSET:
            return httpx.Response(status, json=json_body, headers=headers)
        return httpx.Response(status, content=content or b"", headers=headers)

    return _answer


def _default_envelope(items: list[Any], total: int) -> dict[str, object]:
    return {"items": items, "size": len(items), "total": total}


def _paged_answer(items: Sequence[Any], envelope: Envelope) -> Answer:
    answered = itertools.count(1)

    def _answer(request: httpx.Request) -> httpx.Response:
        if next(answered) > REQUEST_CAP:
            raise AssertionError(
                f"pagination did not terminate after {REQUEST_CAP} pages"
            )
        params = request.url.params
        missing = [name for name in ("pageOffset", "pageSize") if name not in params]
        assert not missing, f"page request without {missing}: {request.url}"
        offset = int(params["pageOffset"])
        size = int(params["pageSize"])
        page = list(items[offset - 1 : offset - 1 + size])
        return httpx.Response(200, json=envelope(page, len(items)))

    return _answer


class FakeBroker:
    """A routing ``httpx.MockTransport`` handler that records every request.

    Attributes:
        requests: Every request that reached the broker, routed or not.
        unrouted: Requests no route answered; the ``broker`` fixture fails
            the test if any remain at teardown. Clear it in a test that
            provokes one on purpose.
        errors: Every exception an ``answer=`` callable raised, re-raised
            into the caller after recording; :meth:`verify` fails on them.
            A deliberate fault is spelled ``raises=``, which is not
            recorded, and a ``BaseException`` such as ``KeyboardInterrupt``
            passes through unrecorded.
        oauth: The built-in authorization server.
    """

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.unrouted: list[httpx.Request] = []
        self.errors: list[Exception] = []
        self.oauth = FakeAuthorizationServer()
        self._routes: list[Route] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        """Answer one request; the ``httpx.MockTransport`` handler protocol."""
        request.read()
        self.requests.append(request)
        for route in self._routes:
            if route.matches(request):
                route.requests.append(request)
                return route.answer(request)
        if self.oauth.handles(request):
            return self.oauth.answer(request)
        self.unrouted.append(request)
        raise UnroutedRequestError(
            f"no FakeBroker route for {request.method} {request.url}"
        )

    def on(
        self,
        method: str,
        path: str,
        *,
        host: Optional[str] = None,
        status: int = 200,
        json: Any = _UNSET,
        content: Optional[bytes] = None,
        headers: Optional[Mapping[str, str]] = None,
        raises: Optional[BaseException] = None,
        answer: Optional[Answer] = None,
        times: Optional[int] = None,
    ) -> Route:
        """Register an answer for ``method`` + ``path`` (+ ``host``).

        Routes are tried in registration order, before the built-in OAuth
        endpoints. A ``times``-limited route steps aside once used up, so
        a sequence is two registrations::

            broker.on("GET", f"{B2B}/health", status=503, times=1)
            broker.on("GET", f"{B2B}/health")

        Args:
            method: HTTP method, upper case.
            path: Exact URL path; ``{name}`` matches one path segment.
                Query strings are not part of the match — read them off
                :attr:`Route.requests`.
            host: Match only this host, e.g. ``"api.sand.paas.winning.wocio.de"``.
            status: Response status.
            json: JSON body. Leave unset for an empty or ``content`` body.
            content: Raw body bytes, when ``json`` is unset.
            headers: Response headers.
            raises: Raise this into the caller instead of answering, e.g.
                ``httpx.ConnectError("down")`` for a network fault.
            answer: Compute the response from the request instead; every
                static argument is then ignored. An exception it raises is
                recorded in :attr:`errors` and fails the test at teardown.
            times: Answer at most this many requests.

        Returns:
            The route, for assertions on what reached it.
        """
        route = Route(
            method=method,
            pattern=_path_pattern(path),
            host=host,
            answer=(
                _static_answer(status, json, content, headers, raises)
                if answer is None
                else self._recorded(answer)
            ),
            times=times,
        )
        self._routes.append(route)
        return route

    def paged(
        self,
        method: str,
        path: str,
        items: Sequence[Any],
        *,
        host: Optional[str] = None,
        envelope: Envelope = _default_envelope,
    ) -> Route:
        """Serve ``items`` through the vendor's row cursor.

        Each request is answered with the slice its ``pageOffset`` (1-based
        row) and ``pageSize`` query parameters select, wrapped by
        ``envelope``. Both parameters are required: the vendor has no
        defaults a walk could lean on. A walk that asks for more than
        :data:`REQUEST_CAP` pages fails instead of running on. Either fault
        is raised into the caller and recorded in :attr:`errors`, so it
        fails an SDK test at once and a CLI test at teardown.

        Args:
            method: HTTP method, upper case.
            path: URL path, as for :meth:`on`.
            items: The whole collection, in wire form.
            host: Match only this host.
            envelope: Builds the body from the page and the collection size;
                defaults to ``{"items", "size", "total"}``.

        Returns:
            The route, for assertions on the pages requested.
        """
        return self.on(method, path, host=host, answer=_paged_answer(items, envelope))

    def _recorded(self, answer: Answer) -> Answer:
        def _answer(request: httpx.Request) -> httpx.Response:
            try:
                return answer(request)
            except Exception as error:
                self.errors.append(error)
                raise

        return _answer

    def verify(self) -> None:
        """Fail when a request went unrouted or a route's answer raised.

        Raises:
            AssertionError: Naming every unrouted request and every
                recorded answer error.
        """
        unrouted = [f"{req.method} {req.url}" for req in self.unrouted]
        assert not unrouted, f"requests no FakeBroker route answered: {unrouted}"
        errors = [repr(error) for error in self.errors]
        assert not errors, f"FakeBroker route answers raised: {errors}"

    def api_requests(self) -> list[httpx.Request]:
        """Every recorded request that is not to the OAuth endpoints."""
        return [request for request in self.requests if not self.oauth.handles(request)]

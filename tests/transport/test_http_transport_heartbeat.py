"""The DEBUG heartbeat line the transport logs for every response.

``HTTP {METHOD} {path} -> {status} ({elapsed_ms} ms)`` on the documented
logger ``smartbroker_plus_sdk._transport._http_transport``. It carries the
request path only — no scheme, host, query or fragment — and the latency of
the round trip in integer milliseconds, excluding the bearer resolution
before it: a refresh would otherwise be reported as the request's latency.
"""

import logging
import re
import time

import httpx
import pytest
from mockito import when

import tests.transport._wire as wire
from smartbroker_plus_sdk import NotFoundError
from smartbroker_plus_sdk.trading import Paging, PositionListFilters
from tests._fake_broker import (
    B2B,
    Answer,
    FakeBroker,
)
from tests._public_client import (
    TOKEN_URL,
)
from tests._wire_shapes import (
    account_numbers_json,
)

_HEARTBEAT = re.compile(r"^HTTP (\w+) (\S+) -> (\d+) \((\d+) ms\)$")

# Fake-clock costs, chosen far apart so a duration names its source.
_REFRESH_COST_SECONDS = 5.0
_ROUND_TRIP_SECONDS = 0.25


def _heartbeats(caplog: pytest.LogCaptureFixture) -> list[re.Match[str]]:
    lines = (
        _HEARTBEAT.match(record.getMessage())
        for record in caplog.records
        if record.name == wire.TRANSPORT_LOGGER and record.levelno == logging.DEBUG
    )
    return [line for line in lines if line is not None]


def _only_heartbeat(caplog: pytest.LogCaptureFixture) -> re.Match[str]:
    lines = _heartbeats(caplog)
    assert len(lines) == 1, lines
    return lines[0]


def _positions_json() -> dict[str, object]:
    return {"items": [], "size": 0, "total": 0}


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", wire.FLAVOURS)
class TestHeartbeatLine:
    """One heartbeat per response, path only, integer milliseconds."""

    async def test_carries_the_path_only(
        self, flavour: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        broker = FakeBroker()
        broker.on(
            "GET",
            f"{B2B}/portfolios/{wire.PORTFOLIO_ID}/positions",
            json=_positions_json(),
        )
        client = wire.client_for(flavour, broker)
        filters = PositionListFilters(paging=Paging(page_offset=2, page_size=20))

        with caplog.at_level(logging.DEBUG, logger=wire.TRANSPORT_LOGGER):
            await wire.settle(
                client.positions.get_positions(wire.PORTFOLIO_ID, filters=filters)
            )

        assert broker.requests[0].url.query
        line = _only_heartbeat(caplog)
        assert line.groups()[:3] == (
            "GET",
            f"/b2b/api/v1/portfolios/{wire.PORTFOLIO_ID}/positions",
            "200",
        )
        assert "?" not in line.string
        assert "pageOffset" not in line.string
        assert "example.com" not in line.string
        assert "https://" not in line.string

    async def test_reports_the_status_of_an_error_response(
        self, flavour: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.DEBUG, logger=wire.TRANSPORT_LOGGER):
            with pytest.raises(NotFoundError):
                broker = FakeBroker()
                wire.answer(broker, wire.get_one, status=404, json={"status": 404})
                await wire.drive(flavour, broker, wire.get_one)

        line = _only_heartbeat(caplog)
        assert line.groups()[:3] == ("GET", wire.PROFILE_PATH, "404")


class _FakeClock:
    """A ``perf_counter`` stand-in that advances only when told to."""

    def __init__(self) -> None:
        self.seconds: float = 0

    def read(self) -> float:
        return self.seconds

    def costing(self, seconds: float, respond: Answer) -> Answer:
        """Wrap an answer so that answering takes ``seconds``."""

        def _answer(request: httpx.Request) -> httpx.Response:
            self.seconds += seconds
            return respond(request)

        return _answer


def _on_fake_clock() -> _FakeClock:
    clock = _FakeClock()
    when(time).perf_counter().thenAnswer(clock.read)
    return clock


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", wire.FLAVOURS)
class TestResponseTiming:
    """The heartbeat reports the round trip, not the refresh before it."""

    async def test_excludes_bearer_resolution(
        self, flavour: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        clock = _on_fake_clock()
        broker = FakeBroker()

        def _profile(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=account_numbers_json())

        wire.answer(
            broker, wire.get_one, answer=clock.costing(_ROUND_TRIP_SECONDS, _profile)
        )
        broker.on(
            "POST",
            httpx.URL(TOKEN_URL).path,
            answer=clock.costing(_REFRESH_COST_SECONDS, broker.oauth.answer),
        )
        client = wire.client_for(flavour, broker)
        wire.expire_bearer(client)

        with caplog.at_level(logging.DEBUG, logger=wire.TRANSPORT_LOGGER):
            await wire.settle(wire.get_one(client))

        assert len(broker.requests) == 2
        line = _only_heartbeat(caplog)
        assert int(line.group(4)) == round(_ROUND_TRIP_SECONDS * 1000)

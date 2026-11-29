"""The transport's log lines name a request by its redacted endpoint shape.

A resource path interpolates the identifiers the project rules forbid
exposing. The exception message already reduces the path to its endpoint
shape; the log lines the transport writes beside it — the retry-exhausted
WARNING on the default path, the request line and the response heartbeat at
tier 1 — must do the same, or the log shows what the message hides.
"""

import logging

import pytest

import tests.transport._wire as wire
from smartbroker_plus_sdk import RetryExhaustedError
from tests._fake_broker import (
    B2B,
    FakeBroker,
)

_IDENTIFIERS = (wire.PORTFOLIO_ID, wire.ACCOUNT_NUMBER)
_POSITIONS_SHAPE = "/b2b/api/v1/portfolios/{id}/account/{id}/positions"


def _positions_unavailable() -> FakeBroker:
    broker = FakeBroker()
    broker.on(
        "GET",
        f"{B2B}/portfolios/{wire.PORTFOLIO_ID}/account/{wire.ACCOUNT_NUMBER}/positions",
        status=503,
        json={"status": 503},
    )
    return broker


async def _list_positions_until_exhausted(flavour: str, broker: FakeBroker) -> None:
    client = wire.client_for(flavour, broker)
    with pytest.raises(RetryExhaustedError):
        await wire.settle(
            client.positions.get_positions_for_account(
                wire.PORTFOLIO_ID, wire.ACCOUNT_NUMBER
            )
        )


def _assert_no_identifier(lines: list[str]) -> None:
    for line in lines:
        for identifier in _IDENTIFIERS:
            assert identifier not in line, line


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", wire.FLAVOURS)
class TestRetryExhaustedWarning:
    """Giving up on an identifier-bearing GET logs its endpoint shape."""

    async def test_names_the_redacted_endpoint_shape(
        self, flavour: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        broker = _positions_unavailable()

        with caplog.at_level(logging.WARNING, logger=wire.TRANSPORT_LOGGER):
            await _list_positions_until_exhausted(flavour, broker)

        assert wire.exhausted_lines(caplog) == [
            f"retry exhausted for GET {_POSITIONS_SHAPE} after 4 attempts"
        ]
        _assert_no_identifier(wire.transport_lines(caplog, logging.WARNING))


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", wire.FLAVOURS)
class TestTierOneDebugLines:
    """The request line and the heartbeat name the endpoint shape, never an id."""

    async def test_request_and_heartbeat_lines_carry_the_redacted_path(
        self, flavour: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        broker = _positions_unavailable()

        with caplog.at_level(logging.DEBUG, logger=wire.TRANSPORT_LOGGER):
            await _list_positions_until_exhausted(flavour, broker)

        debug_lines = wire.transport_lines(caplog, logging.DEBUG)
        attempts = len(broker.requests)
        heartbeats = [
            match.groups()[:3]
            for match in map(wire.HEARTBEAT.match, debug_lines)
            if match is not None
        ]
        assert debug_lines.count(f"HTTP GET {_POSITIONS_SHAPE}") == attempts
        assert len(heartbeats) == attempts
        assert set(heartbeats) == {("GET", _POSITIONS_SHAPE, "503")}
        _assert_no_identifier(debug_lines)


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", wire.FLAVOURS)
class TestKnownLimitationEndpointWordInIdentifierSlot:
    """Characterises a known limitation, not a guarantee.

    Redaction matches a segment by value against the SDK's endpoint words,
    not by its position, so an identifier that equals one of those words is
    kept. A redesign that redacts by slot should invert this assertion.
    """

    async def test_an_identifier_equal_to_an_endpoint_word_is_kept(
        self, flavour: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        broker = FakeBroker()
        broker.on(
            "GET",
            f"{B2B}/portfolios/open/account/me/positions",
            status=503,
            json={"status": 503},
        )
        client = wire.client_for(flavour, broker)

        with caplog.at_level(logging.WARNING, logger=wire.TRANSPORT_LOGGER):
            with pytest.raises(RetryExhaustedError):
                await wire.settle(
                    client.positions.get_positions_for_account("open", "me")
                )

        assert wire.exhausted_lines(caplog) == [
            "retry exhausted for GET "
            "/b2b/api/v1/portfolios/open/account/me/positions after 4 attempts"
        ]

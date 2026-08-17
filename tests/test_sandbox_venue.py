"""Unit coverage for the venue-state probe.

The probe reads the settlement date the vendor's basic order
calculation reports and compares it against today. The live behaviour it
encodes was observed twice on the same GETTEX instrument: on Saturday
2026-08-15 the calculation answered with a settlement date of Monday
2026-08-17 while the realtime calculation was refusing outright, and on
that Monday, inside market hours, it answered with 2026-08-17 itself.
One calculation, read against today, separates the two.
"""

from __future__ import annotations

import logging
from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest
from mockito import ANY, mock, unstub, when

from tests.sandbox._venue import (  # private-import-allow: test-suite-internal helper
    venue_is_open,
)

_ISIN = "DE0007100000"
_EXCHANGE = "GETTEX"
_SATURDAY = date(2026, 8, 15)
_TRADING_MONDAY = date(2026, 8, 17)


def _client_reporting(trade_date: Any) -> SimpleNamespace:
    """A client whose basic calculation reports ``trade_date``."""
    orders = mock()
    when(orders).calculate(ANY, ANY).thenReturn(
        SimpleNamespace(order_data=SimpleNamespace(trade_date=trade_date)),
    )
    return SimpleNamespace(orders=orders)


def _probe(client: Any, today: date = _SATURDAY) -> bool:
    return venue_is_open(
        client,
        portfolio_id="P-MUT",
        isin=_ISIN,
        exchange=_EXCHANGE,
        today=today,
    )


class TestVenueOpen:
    def test_settlement_date_equal_to_today_reads_as_open(self) -> None:
        try:
            assert _probe(_client_reporting("20260815000000")) is True
        finally:
            unstub()

    def test_settlement_date_before_today_reads_as_open(self) -> None:
        """A stale-but-earlier date is not evidence the venue is shut."""
        try:
            assert _probe(_client_reporting("20260814000000")) is True
        finally:
            unstub()


class TestVenueClosed:
    def test_settlement_date_after_today_reads_as_closed(self) -> None:
        """The Saturday observation: settlement rolls to the next Monday."""
        try:
            assert _probe(_client_reporting("20260817000000")) is False
        finally:
            unstub()


class TestBothObservedReadings:
    """The two live readings, as the vendor actually answered them.

    The pair is what makes the probe's contract evidence rather than
    inference: the same instrument and venue, one calculation each,
    read two days apart. Recorded in the captured-responses corpus
    README under "Observed venue state".
    """

    def test_the_closed_saturday_reading(self) -> None:
        """2026-08-15: settlement named the following Monday."""
        try:
            assert _probe(_client_reporting("20260817000000"), _SATURDAY) is False
        finally:
            unstub()

    def test_the_open_monday_reading(self) -> None:
        """2026-08-17 08:09 CEST: settlement named that same day.

        The reading the closed-venue observation could only imply. A
        probe wrong in the "always closed" direction would answer this
        one False and skip the tier into silence.
        """
        try:
            assert _probe(_client_reporting("20260817000000"), _TRADING_MONDAY) is True
        finally:
            unstub()


class TestFailsOpen:
    """Every inconclusive answer resolves to "open", never to "closed"."""

    def test_a_rejected_calculation_reads_as_open(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        try:
            orders = mock()
            when(orders).calculate(ANY, ANY).thenRaise(RuntimeError("boom"))
            with caplog.at_level(logging.WARNING, logger="sandbox.venue"):
                assert _probe(SimpleNamespace(orders=orders)) is True
            assert "assuming open" in caplog.text
        finally:
            unstub()

    @pytest.mark.parametrize(
        "trade_date",
        [None, "", "2026", 20260817, "notadate"],
        ids=["missing", "empty", "too-short", "not-a-string", "unparseable"],
    )
    def test_an_unusable_trade_date_reads_as_open(
        self, trade_date: Any, caplog: pytest.LogCaptureFixture
    ) -> None:
        try:
            with caplog.at_level(logging.WARNING, logger="sandbox.venue"):
                assert _probe(_client_reporting(trade_date)) is True
            assert "assuming open" in caplog.text
        finally:
            unstub()

    def test_a_response_without_order_data_reads_as_open(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        try:
            orders = mock()
            when(orders).calculate(ANY, ANY).thenReturn(SimpleNamespace())
            with caplog.at_level(logging.WARNING, logger="sandbox.venue"):
                assert _probe(SimpleNamespace(orders=orders)) is True
            assert "assuming open" in caplog.text
        finally:
            unstub()


class TestLogging:
    def test_a_closed_venue_is_logged_with_both_dates(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        try:
            with caplog.at_level(logging.INFO, logger="sandbox.venue"):
                _probe(_client_reporting("20260817000000"))
            assert "2026-08-17" in caplog.text
            assert "2026-08-15" in caplog.text
            assert "closed" in caplog.text
        finally:
            unstub()

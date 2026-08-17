"""Unit tests for the two-holding positions-walk scenario's own logic.

The scenario itself is a live tracer and only runs under
``--sandbox=mutating``. Its guards and its assertions are pure over what
the vendor returned, though, and each of them decides something that
fails quietly if it is wrong: a guard that does not fire reports a
single-page pass as a walk, and a depot read-back that accepts the wrong
shape reports a leak as a clean teardown. Those decisions are pinned
here, network-free.
"""

from __future__ import annotations

import itertools
from types import SimpleNamespace
from typing import Iterator, cast

import pytest
from mockito import unstub

from smartbroker_plus_sdk import Positions, SmartbrokerClient
from smartbroker_plus_sdk.exceptions import ValidationError
from tests.sandbox.mutating._assets import (  # private-import-allow: test-suite-internal helper
    DEUTSCHE_TELEKOM_GETTEX,
    MERCEDES_BENZ_GETTEX,
)
from tests.sandbox.mutating.test_positions_paging import (  # private-import-allow: test-suite-internal helper
    WALK_ASSETS,
    _assert_depot_flattened,
    _assert_walk_paginated,
    _skip_unless_both_can_be_priced,
    _skip_unless_depot_is_empty,
)

_OTHER_ISIN = "DE0001234567"  # pragma: allowlist secret


def _position_json(isin: str) -> dict[str, object]:
    return {
        "isin": isin,
        "assetName": "Test Instrument",
        "assetQuotation": "UNIT",
        "instrumentType": "SHARE",
        "custodyCountry": "DE",
        "currency": "EUR",
        "units": 1.0,
    }


def _page(*isins: str) -> Positions:
    """Build a positions page carrying one row per ISIN."""
    items = [_position_json(isin) for isin in isins]
    return Positions.model_validate(
        {"items": items, "size": len(items), "total": len(items)},
    )


def _client_reading_depot(pages: Iterator[Positions]) -> SmartbrokerClient:
    """Build a client whose depot read serves ``pages``, one per call.

    Only ``positions.get_positions`` is reachable, which is all the depot
    helpers touch. The cast is the assertion that this stub stands in for
    the client on exactly that surface — narrower than a suppression, and
    it still fails if a helper reaches for anything else.
    """
    client = SimpleNamespace(
        positions=SimpleNamespace(get_positions=lambda _pid, **_kw: next(pages)),
    )
    return cast(SmartbrokerClient, client)


def _client_with_depot(*isins: str) -> SmartbrokerClient:
    """Build a client whose depot reports ``isins`` on every read."""
    depot = _page(*isins)
    return _client_reading_depot(itertools.repeat(depot))


def _client_quoting(quotable: set[str]) -> SmartbrokerClient:
    """Build a client whose realtime quote answers only for ``quotable``.

    ``resolve_spot`` reads ``orders.calculate_realtime`` first and refuses
    with the vendor's own error type, so this raises that rather than the
    guard's. The whole fallback chain therefore runs, which is what proves
    the guard rejects an unquoted instrument instead of resolving it from a
    last price.

    A ``calculate`` that answers is wired in deliberately: it is what the
    vendor does for an unquoted instrument, and reaching it would mean the
    last-price fallback was left on.
    """

    def calculate_realtime(_pid: str, request: object) -> object:
        isin = getattr(request, "isin", None)
        if isin not in quotable:
            raise ValidationError("Kursabfrage fehlgeschlagen")
        return SimpleNamespace(order_data=SimpleNamespace(realtime_price="10.0"))

    def calculate(_pid: str, _request: object) -> object:
        return SimpleNamespace(order_data=SimpleNamespace(last_price="9.5"))

    client = SimpleNamespace(
        orders=SimpleNamespace(
            calculate_realtime=calculate_realtime,
            calculate=calculate,
        ),
    )
    return cast(SmartbrokerClient, client)


class TestTheScenarioWalksTwoDistinctInstruments:
    """The pair the scenario holds must be able to produce two rows."""

    def test_it_holds_exactly_two_instruments(self) -> None:
        assert len(WALK_ASSETS) == 2

    def test_the_two_instruments_are_distinct(self) -> None:
        assert WALK_ASSETS[0].isin != WALK_ASSETS[1].isin

    def test_both_instruments_share_one_venue(self) -> None:
        """One venue probe governs both legs, so both must be on it."""
        assert MERCEDES_BENZ_GETTEX.exchange == DEUTSCHE_TELEKOM_GETTEX.exchange

    def test_neither_instrument_needs_a_crypto_account(self) -> None:
        """The sandbox provisions none, so a crypto leg cannot settle."""
        assert all(asset.asset_class == "EQUITY" for asset in WALK_ASSETS)


class TestThePriceableGuard:
    """A leg the vendor will not quote must stop the scenario, by name."""

    def test_it_passes_when_both_legs_are_quoted(self) -> None:
        try:
            client = _client_quoting({asset.isin for asset in WALK_ASSETS})
            _skip_unless_both_can_be_priced(client, "P1")
        finally:
            unstub()

    def test_it_skips_naming_the_leg_that_is_not_quoted(self) -> None:
        """This is the sandbox's actual shape: one instrument has a feed."""
        try:
            blocked = WALK_ASSETS[1]
            quotable = {asset.isin for asset in WALK_ASSETS} - {blocked.isin}
            client = _client_quoting(quotable)
            with pytest.raises(pytest.skip.Exception, match=blocked.isin):
                _skip_unless_both_can_be_priced(client, "P1")
        finally:
            unstub()

    def test_it_skips_when_neither_leg_is_quoted(self) -> None:
        try:
            client = _client_quoting(set())
            with pytest.raises(pytest.skip.Exception, match="will not quote"):
                _skip_unless_both_can_be_priced(client, "P1")
        finally:
            unstub()


class TestTheEmptyDepotGuard:
    """A foreign holding would add a page the walk did not place."""

    def test_it_passes_on_an_empty_depot(self) -> None:
        try:
            _skip_unless_depot_is_empty(_client_with_depot(), "P1")
        finally:
            unstub()

    def test_it_skips_when_the_depot_holds_something_already(self) -> None:
        try:
            client = _client_with_depot(_OTHER_ISIN)
            with pytest.raises(pytest.skip.Exception, match="already holds"):
                _skip_unless_depot_is_empty(client, "P1")
        finally:
            unstub()

    def test_it_skips_even_when_the_holding_is_one_of_its_own(self) -> None:
        """A leftover from an earlier run is still not this walk's row."""
        try:
            client = _client_with_depot(MERCEDES_BENZ_GETTEX.isin)
            with pytest.raises(pytest.skip.Exception, match="already holds"):
                _skip_unless_depot_is_empty(client, "P1")
        finally:
            unstub()


class TestTheWalkAssertion:
    """The walk must have advanced one row at a time, and no further."""

    def test_two_single_row_pages_pass(self) -> None:
        pages = [_page(MERCEDES_BENZ_GETTEX.isin), _page(DEUTSCHE_TELEKOM_GETTEX.isin)]
        _assert_walk_paginated(pages)

    def test_one_page_fails_because_one_row_cannot_paginate(self) -> None:
        with pytest.raises(AssertionError, match="one row at a time"):
            _assert_walk_paginated([_page(MERCEDES_BENZ_GETTEX.isin)])

    def test_an_empty_page_fails(self) -> None:
        pages = [_page(MERCEDES_BENZ_GETTEX.isin), _page()]
        with pytest.raises(AssertionError, match="empty page"):
            _assert_walk_paginated(pages)

    def test_an_over_wide_page_fails(self) -> None:
        pages = [
            _page(MERCEDES_BENZ_GETTEX.isin, DEUTSCHE_TELEKOM_GETTEX.isin),
            _page(_OTHER_ISIN),
        ]
        with pytest.raises(AssertionError, match="pageSize is not being applied"):
            _assert_walk_paginated(pages)

    def test_a_repeated_row_fails_as_a_misread_cursor(self) -> None:
        """Two pages serving one row is what a page-index misread looks like."""
        pages = [_page(MERCEDES_BENZ_GETTEX.isin), _page(MERCEDES_BENZ_GETTEX.isin)]
        with pytest.raises(AssertionError, match="row cursor"):
            _assert_walk_paginated(pages)


class TestTheDepotReadBack:
    """The teardown is believed only once the depot says so."""

    def test_an_empty_depot_passes(self) -> None:
        try:
            client = _client_with_depot()
            _assert_depot_flattened(client, "P1", sleep=_no_wait)
        finally:
            unstub()

    def test_a_foreign_holding_does_not_count_as_a_leak(self) -> None:
        """Only the instruments the scenario acquired are its to flatten."""
        try:
            client = _client_with_depot(_OTHER_ISIN)
            _assert_depot_flattened(client, "P1", sleep=_no_wait)
        finally:
            unstub()

    def test_a_remaining_holding_fails_naming_the_instrument(self) -> None:
        try:
            client = _client_with_depot(DEUTSCHE_TELEKOM_GETTEX.isin)
            with pytest.raises(AssertionError, match=DEUTSCHE_TELEKOM_GETTEX.isin):
                _assert_depot_flattened(client, "P1", sleep=_no_wait)
        finally:
            unstub()

    def test_it_retries_before_reporting_a_leak(self) -> None:
        """A depot that clears on a later read is not a leak."""
        try:
            waits: list[float] = []
            client = _client_reading_depot(
                iter(
                    [
                        _page(MERCEDES_BENZ_GETTEX.isin),
                        _page(MERCEDES_BENZ_GETTEX.isin),
                        _page(),
                    ],
                ),
            )
            _assert_depot_flattened(client, "P1", sleep=waits.append)
            assert len(waits) == 2
        finally:
            unstub()


def _no_wait(_seconds: float) -> None:
    """Skip the depot poll's delay."""

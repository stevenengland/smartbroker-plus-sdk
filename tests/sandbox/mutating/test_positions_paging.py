"""Live mutating-tier witness for the positions page walk.

``positions.iter_pages`` implements the vendor's row-cursor convention.
That convention is pinned against a stub in the unit tier and witnessed
live on two sibling endpoints — the order drain and the
account-transactions walk — but never on positions itself, and the
readonly tier cannot supply the witness: positions arrive from settled
trades and that tier never places an order. The portfolio reported
``total: 0`` on a closed-venue reading and again on an open-venue one,
so the readonly walk tests skip by data rather than by choice.

This module supplies the witness by holding two instruments at once for
the length of one walk. Two rows is the minimum that proves anything: it
advances the cursor off its first row, and it takes the walk's stopping
condition on a page the server actually served rather than on the first
page it ever asked for.

Both holdings are equities on GETTEX. The crypto leg this scenario was
first drafted around is unavailable — no sandbox portfolio carries a
crypto account, so a crypto BUY cannot settle and the walk would be left
with the single row it already had.

Against the sandbox this skips, and the reason is provisioning rather
than choice: measured on 2026-08-17 with GETTEX trading, the sandbox
settles exactly one instrument. Mercedes-Benz fills in about a second;
Deutsche Telekom, SAP, Siemens, Allianz and BASF were each accepted and
then rested ``OPEN`` without filling, because the vendor carries no live
price for them there. See the corpus README's *Observed instrument
fillability*. The scenario is kept rather than deferred — the guard is
honest about what it did not observe, and it engages by itself the moment
a second instrument is priced, or when pointed at an environment that
prices two.
"""

from __future__ import annotations

import time
from decimal import Decimal
from typing import Callable, Optional

import pytest

from smartbroker_plus_sdk import (
    Paging,
    Position,
    PositionListFilters,
    Positions,
    SmartbrokerClient,
)
from .._guards import SpotResolutionError, resolve_spot
from ._assets import DEUTSCHE_TELEKOM_GETTEX, MERCEDES_BENZ_GETTEX, _AssetRef
from ._cleanup_registry import CleanupRegistry
from ._round_trip import place_market, poll_until_executed

WALK_ASSETS: tuple[_AssetRef, ...] = (
    MERCEDES_BENZ_GETTEX,
    DEUTSCHE_TELEKOM_GETTEX,
)
"""The instruments held simultaneously for the length of one walk.

Two equities on one venue, so a single venue probe governs both legs and
both fill inside the same window.
"""

_UNITS = 1.0
"""Order size for each leg.

Whole units: the vendor rejects a fractional equity size outright.
"""

_WALK_PAGE_SIZE = 1
"""Rows per page during the walk — one, so every holding is its own page."""

_EXPECTED_PAGES = len(WALK_ASSETS)

_DEPOT_POLL_INTERVAL_S = 2.0
_DEPOT_POLL_MAX = 5

_PositionKey = tuple[str, str, str]


def _key(position: Position) -> _PositionKey:
    """Identify a position by the only natural key the model carries.

    Args:
        position: The position to key.

    Returns:
        The instrument plus the two fields that can legitimately repeat
        it within one portfolio. ``Position`` carries no server-assigned
        id, so there is nothing narrower to use.
    """
    return (position.isin, position.custody_country, position.currency)


def _reported_total(client: SmartbrokerClient, portfolio_id: str) -> int:
    """Return the endpoint's own count of the portfolio's positions.

    Read with the smallest page the endpoint serves, so the count comes
    back independently of the walk rather than as a by-product of it.

    Args:
        client: Sandbox client bound to the mutating tier.
        portfolio_id: Mutating-tier portfolio id.

    Returns:
        The ``total`` the listing reports.
    """
    counted = client.positions.get_positions(
        portfolio_id,
        filters=PositionListFilters(paging=Paging(page_size=_WALK_PAGE_SIZE)),
    )
    return counted.total


def _held_units(client: SmartbrokerClient, portfolio_id: str) -> dict[str, float]:
    """Return the depot's units per ISIN, read live.

    Args:
        client: Sandbox client bound to the mutating tier.
        portfolio_id: Mutating-tier portfolio id.

    Returns:
        Units the depot reports, keyed by ISIN.
    """
    depot = client.positions.get_positions(portfolio_id)
    return {position.isin: position.units for position in depot.items}


def _is_priceable(
    client: SmartbrokerClient, portfolio_id: str, asset: _AssetRef
) -> bool:
    """Report whether the vendor will quote ``asset`` live right now.

    A live quote is what a MARKET order fills against, so this is the
    signal for "a BUY of this instrument will settle". ``tradeability``
    is deliberately **not** used: it answers whether the portfolio may
    trade the instrument, and it reports ``tradeable: true`` for
    instruments this sandbox carries no price feed for — a MARKET BUY on
    one of those is accepted and then cancelled unfilled.

    ``allow_last_price`` stays off, and that is the whole point. The
    basic calculation answers for an unquoted instrument and reports a
    last price, so a fallback would resolve a number for exactly the
    instruments this is meant to reject.

    Args:
        client: Sandbox client bound to the mutating tier.
        portfolio_id: Mutating-tier portfolio id.
        asset: The instrument to price.

    Returns:
        :data:`True` when a realtime quote came back.
    """
    try:
        resolve_spot(
            client,
            isin=asset.isin,
            exchange=asset.exchange,
            units=Decimal(str(_UNITS)),
            portfolio_id=portfolio_id,
        )
    except SpotResolutionError:
        return False
    return True


def _skip_unless_both_can_be_priced(
    client: SmartbrokerClient,
    portfolio_id: str,
) -> None:
    """Skip, naming the instrument, unless both legs will actually fill.

    One holding cannot paginate, so a scenario that acquired a single
    instrument would report a single-page pass as a walk. Refusing before
    anything is placed is what keeps that from happening — and what keeps
    an unfillable leg from surfacing as a settlement timeout after the
    other leg is already in the depot.

    Args:
        client: Sandbox client bound to the mutating tier.
        portfolio_id: Mutating-tier portfolio id.
    """
    for asset in WALK_ASSETS:
        if not _is_priceable(client, portfolio_id, asset):
            pytest.skip(
                f"the vendor will not quote {asset.isin} on {asset.exchange}, "
                "so a MARKET BUY of it would be cancelled rather than filled, "
                "and one holding cannot paginate",
            )


def _skip_unless_depot_is_empty(
    client: SmartbrokerClient,
    portfolio_id: str,
) -> None:
    """Skip unless the depot is empty, so two holdings mean two rows.

    The walk counts pages, and a holding this scenario did not place
    would add one. The readonly and mutating tiers may share a
    portfolio, so a foreign holding is a configuration this can meet
    rather than a defect; a skip says which, where an assertion would
    report it as a paging failure.

    Args:
        client: Sandbox client bound to the mutating tier.
        portfolio_id: Mutating-tier portfolio id.
    """
    held = _held_units(client, portfolio_id)
    if held:
        pytest.skip(
            f"the portfolio already holds {len(held)} position(s) this "
            "scenario did not place, so its page count would not be the "
            "walk's own",
        )


def _acquire(
    client: SmartbrokerClient,
    portfolio_id: str,
    registry: CleanupRegistry,
    asset: _AssetRef,
) -> None:
    """Settle one holding in ``asset`` and register it for teardown.

    The position is registered before the order is placed, so a BUY that
    settles and then fails the poll is still recovered by the registry's
    safety net rather than left in the depot.

    Args:
        client: Sandbox client bound to the mutating tier.
        portfolio_id: Mutating-tier portfolio id.
        registry: Cleanup registry the order and holding are recorded with.
        asset: The instrument to acquire.
    """
    registry.register_open_position(asset=asset)
    order = place_market(
        client,
        portfolio_id,
        registry,
        asset=asset,
        direction="BUY",
        units=_UNITS,
        account_lookup=lambda _asset_class: None,
    )
    poll_until_executed(client, portfolio_id, str(order.number))


def _flatten(
    client: SmartbrokerClient,
    portfolio_id: str,
    registry: CleanupRegistry,
    asset: _AssetRef,
) -> None:
    """Close the holding in ``asset`` with a settled MARKET SELL.

    Args:
        client: Sandbox client bound to the mutating tier.
        portfolio_id: Mutating-tier portfolio id.
        registry: Cleanup registry the closing SELL is registered with.
        asset: The instrument to flatten.
    """
    order = place_market(
        client,
        portfolio_id,
        registry,
        asset=asset,
        direction="SELL",
        units=_UNITS,
        account_lookup=lambda _asset_class: None,
    )
    poll_until_executed(client, portfolio_id, str(order.number))


def _assert_walk_paginated(pages: list[Positions]) -> None:
    """Require the walk to have served one row per page, twice.

    Args:
        pages: The pages ``iter_pages`` yielded.

    Raises:
        AssertionError: The page count, a page's width, or the rows'
            distinctness contradicts a row cursor advancing one row at a
            time.
    """
    assert len(pages) == _EXPECTED_PAGES, (
        f"iter_pages yielded {len(pages)} page(s) at pageSize "
        f"{_WALK_PAGE_SIZE} against {_EXPECTED_PAGES} holdings, so the "
        "cursor did not advance one row at a time"
    )
    assert all(page.items for page in pages), (
        "iter_pages emitted an empty page, which the walk is meant to stop "
        "before rather than yield"
    )
    assert all(len(page.items) <= _WALK_PAGE_SIZE for page in pages), (
        f"a page carried more than the requested {_WALK_PAGE_SIZE} row, so "
        "pageSize is not being applied"
    )
    keys = [_key(position) for page in pages for position in page.items]
    assert len(set(keys)) == len(keys), (
        "the walk served the same position on both pages, so pageOffset was "
        "read as a page index rather than as a row cursor"
    )


def _assert_flat_walk_agrees(
    client: SmartbrokerClient,
    portfolio_id: str,
    pages: list[Positions],
) -> None:
    """Require ``iter_all`` to be exactly the flattening of the pages.

    Args:
        client: Sandbox client bound to the mutating tier.
        portfolio_id: Mutating-tier portfolio id.
        pages: The pages ``iter_pages`` yielded.

    Raises:
        AssertionError: The two surfaces disagree on content or order.
    """
    from_pages = [_key(position) for page in pages for position in page.items]
    from_flat = [
        _key(position)
        for position in client.positions.iter_all(
            portfolio_id,
            page_size=_WALK_PAGE_SIZE,
        )
    ]
    assert from_pages == from_flat, (
        "flattening iter_pages did not reproduce iter_all in the same order, "
        "so the two surfaces have drifted"
    )


def _assert_walk_matches_reported_total(
    client: SmartbrokerClient,
    portfolio_id: str,
    pages: list[Positions],
) -> None:
    """Require the rows walked to match the count the endpoint reports.

    Args:
        client: Sandbox client bound to the mutating tier.
        portfolio_id: Mutating-tier portfolio id.
        pages: The pages ``iter_pages`` yielded.

    Raises:
        AssertionError: The walk covered a prefix of the result set, or
            the endpoint's own count is not trustworthy.
    """
    walked = sum(len(page.items) for page in pages)
    reported = _reported_total(client, portfolio_id)
    assert walked == reported, (
        f"the walk served {walked} position(s) but the endpoint reports "
        f"{reported}, so one of the two does not describe the portfolio"
    )


def _assert_depot_flattened(
    client: SmartbrokerClient,
    portfolio_id: str,
    *,
    sleep: Optional[Callable[[float], None]] = None,
) -> None:
    """Read the depot back and require both instruments gone.

    The depot can still report a just-sold holding for a moment after
    the closing SELL settles, so the read is retried before it is
    believed. Reading it at all is the point: a green suite cannot tell
    a flatten that worked from a teardown that silently skipped.

    Args:
        client: Sandbox client bound to the mutating tier.
        portfolio_id: Mutating-tier portfolio id.
        sleep: Delay function, injected so tests need not wait. Left
            ``None``, :func:`time.sleep` is looked up on each wait rather
            than captured as a default, matching
            :func:`tests.sandbox.mutating._round_trip.submit_with_retry`.

    Raises:
        AssertionError: The depot still reports units in either
            instrument once the polling window closes.
    """
    still_held: list[str] = []
    for attempt in range(_DEPOT_POLL_MAX):
        held = _held_units(client, portfolio_id)
        still_held = [asset.isin for asset in WALK_ASSETS if held.get(asset.isin)]
        if not still_held:
            return
        if attempt + 1 < _DEPOT_POLL_MAX:
            wait = time.sleep if sleep is None else sleep
            wait(_DEPOT_POLL_INTERVAL_S)
    raise AssertionError(
        f"the depot still reports units in {', '.join(still_held)} after the "
        "closing SELLs settled, so the scenario did not leave the tier "
        "net-zero"
    )


def test_the_page_walk_advances_across_two_live_holdings(
    sandbox_mutating_client: SmartbrokerClient,
    mutating_portfolio_id: str,
    cleanup_registry: CleanupRegistry,
    require_open_venue: None,
) -> None:
    """Hold two instruments, walk the listing a row at a time, then flatten.

    One live scenario rather than several, because the claims are all
    about the same depot state and that state costs four real orders to
    establish. The walk is taken while both holdings are settled; the
    flatten and the depot read-back close it.
    """
    client = sandbox_mutating_client
    _skip_unless_both_can_be_priced(client, mutating_portfolio_id)
    _skip_unless_depot_is_empty(client, mutating_portfolio_id)

    for asset in WALK_ASSETS:
        _acquire(client, mutating_portfolio_id, cleanup_registry, asset)

    pages = list(
        client.positions.iter_pages(
            mutating_portfolio_id,
            page_size=_WALK_PAGE_SIZE,
        )
    )
    _assert_walk_paginated(pages)
    _assert_flat_walk_agrees(client, mutating_portfolio_id, pages)
    _assert_walk_matches_reported_total(client, mutating_portfolio_id, pages)

    for asset in WALK_ASSETS:
        _flatten(client, mutating_portfolio_id, cleanup_registry, asset)
    _assert_depot_flattened(client, mutating_portfolio_id)

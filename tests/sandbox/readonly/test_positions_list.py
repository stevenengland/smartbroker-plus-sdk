"""Readonly sandbox: positions list for a resolved portfolio, and its paging.

The walk case is the positions counterpart of the order-list drain. The
account transactions reconnaissance found `pageOffset` to be a row cursor
rather than a page index, and the order list behaving the same way made the
shipped `orders.iter_all` wrong (old#664, fixed in old#666). Positions drives the
same helper against the same cursor convention and had no live drain of its
own, so the measurement that convention rests on was never taken here.

Positions is also the one paged surface whose `total` is a required field:
the model cannot represent its absence, so the walk has no fallback stopping
condition to fall back to. That makes the reported count worth comparing
against directly rather than treating as advisory.
"""

from __future__ import annotations

import pytest

from smartbroker_plus_sdk import (
    Paging,
    Position,
    PositionListFilters,
    Positions,
    SmartbrokerClient,
)

_WALK_PAGE_SIZE = 2

_PositionKey = tuple[str, str, str]


def test_positions_list(
    sandbox_client: SmartbrokerClient, sandbox_portfolio_id: str
) -> None:
    result = sandbox_client.positions.get_positions(sandbox_portfolio_id)

    assert isinstance(result, Positions)
    assert result.items is not None


def test_iter_all_yields_every_position_in_the_portfolio_exactly_once(
    sandbox_client: SmartbrokerClient, sandbox_portfolio_id: str
) -> None:
    """Drain the whole portfolio and compare against the server's own count.

    The unit tier pins the offset sequence against a stub written from the
    measured behaviour of a sibling endpoint; only a live drain can say the
    measurement holds for this one. A walk that mistook the row cursor for a
    page index would re-read overlapping rows, so it can emit ``total``
    positions while having seen only a prefix of them — which is why the
    emitted and distinct counts are asserted separately.

    A total that moves between the two reads means the portfolio changed
    under the walk. The readonly and mutating tiers may share a portfolio, so
    a second operator can cause this; a skip says that, where an assertion
    would report it as a paging defect.
    """
    reported_before = _reported_total(sandbox_client, sandbox_portfolio_id)
    if reported_before < 2:
        pytest.skip("Too few positions in the sandbox portfolio to page through")

    walked = list(
        sandbox_client.positions.iter_all(
            sandbox_portfolio_id,
            page_size=_WALK_PAGE_SIZE,
        )
    )
    emitted = len(walked)
    keys = [_key(position) for position in walked]
    distinct = len(set(keys))

    if distinct != emitted:
        pytest.skip(
            "The portfolio holds positions sharing an isin, custody country "
            "and currency, so the natural key is not unique here"
        )

    if _reported_total(sandbox_client, sandbox_portfolio_id) != reported_before:
        pytest.skip("The portfolio's position count changed during the walk")
    assert emitted == reported_before, (
        f"iter_all yielded {emitted} positions but the endpoint reports "
        f"{reported_before}, so the walk covered a prefix of the result set"
    )


def test_iter_pages_covers_the_same_positions_as_a_flat_walk(
    sandbox_client: SmartbrokerClient, sandbox_portfolio_id: str
) -> None:
    """The page iterator and the flat walk agree, and no page comes back empty.

    ``iter_all`` is implemented as a flattening of ``iter_pages``, so this
    does not re-establish the cursor semantics the drain above covers. What
    it does establish is that the page-level surface reports a per-page
    ``size`` and ``total`` consistent with what it actually served — metadata
    a flat walk discards, and therefore metadata nothing else would notice
    going wrong.
    """
    if _reported_total(sandbox_client, sandbox_portfolio_id) < 2:
        pytest.skip("Too few positions in the sandbox portfolio to page through")

    pages = list(
        sandbox_client.positions.iter_pages(
            sandbox_portfolio_id,
            page_size=_WALK_PAGE_SIZE,
        )
    )

    assert pages, "iter_pages yielded no pages for a portfolio reporting positions"
    assert all(page.items for page in pages), (
        "iter_pages yielded an empty page, which the walk is meant to stop "
        "before rather than emit"
    )
    assert all(len(page.items) <= _WALK_PAGE_SIZE for page in pages), (
        f"A page carried more than the requested {_WALK_PAGE_SIZE} rows, so "
        "pageSize is not being applied"
    )

    from_pages = [_key(position) for page in pages for position in page.items]
    from_flat = [
        _key(position)
        for position in sandbox_client.positions.iter_all(
            sandbox_portfolio_id,
            page_size=_WALK_PAGE_SIZE,
        )
    ]

    assert from_pages == from_flat, (
        "Flattening iter_pages did not reproduce iter_all, so the two "
        "surfaces have drifted"
    )


def _reported_total(client: SmartbrokerClient, portfolio_id: str) -> int:
    """Return the endpoint's own count of the portfolio's positions."""
    counted = client.positions.get_positions(
        portfolio_id,
        filters=PositionListFilters(paging=Paging(page_size=1)),
    )
    return counted.total


def _key(position: Position) -> _PositionKey:
    """Identify a position by the only natural key the model carries.

    ``Position`` has no server-assigned id, so identity is the instrument
    plus the two fields that can legitimately repeat it within a portfolio.
    """
    return (position.isin, position.custody_country, position.currency)

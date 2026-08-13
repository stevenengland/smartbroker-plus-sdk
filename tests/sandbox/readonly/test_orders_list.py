"""Readonly sandbox: order list — open and executed scopes, and its paging.

The paging case is load-bearing beyond this endpoint. The account
transactions reconnaissance found `pageOffset` to be a row cursor rather
than a page index, and the order list behaving the same way is what makes
that the vendor's convention rather than a quirk of one surface — and what
made the shipped `iter_all` wrong (#664, fixed in #666).

That case compares three separate live requests positionally, so it rests
on the server answering all three under one reproducible ordering. The
probe below establishes that premise rather than assuming it — and stops
there, because which column produces the ordering is not something the
comparison depends on.
"""

from __future__ import annotations

import pytest

from smartbroker_plus_sdk import (
    OrderDirectionFilter,
    OrderListFilters,
    Orders,
    OrderStateScope,
    Paging,
    SmartbrokerClient,
    SortDirection,
)

_PAGE_SIZE = 3
_UNRECOGNISED_COLUMN = "NOT_A_COLUMN"
_OTHER_COLUMN = "ISIN"
_PAGING_COLUMN = "NUMBER"
_ITER_ALL_PAGE_SIZE = 100


def test_orders_list_open(
    sandbox_client: SmartbrokerClient, sandbox_portfolio_id: str
) -> None:
    filters = OrderListFilters(order_direction=OrderDirectionFilter.ALL)
    result = sandbox_client.orders.list(
        sandbox_portfolio_id,
        scope=OrderStateScope.OPEN,
        filters=filters,
    )

    assert isinstance(result, Orders)
    assert result.total is not None
    assert result.total >= 0


def test_orders_list_executed(
    sandbox_client: SmartbrokerClient, sandbox_portfolio_id: str
) -> None:
    filters = OrderListFilters(order_direction=OrderDirectionFilter.ALL)
    result = sandbox_client.orders.list(
        sandbox_portfolio_id,
        scope=OrderStateScope.EXECUTED,
        filters=filters,
    )

    assert isinstance(result, Orders)
    assert result.total is not None
    assert result.total >= 0


def test_the_ordering_the_paging_probe_rests_on_is_reproducible(
    sandbox_client: SmartbrokerClient, sandbox_portfolio_id: str
) -> None:
    """The paging probe's prerequisite, and nothing else.

    That prerequisite is **reproducibility**, not any particular sort
    key. The paging probe compares three requests positionally, so what
    it needs is that the server answers them all under one ordering —
    directly observable by issuing its exact request twice. Which column
    produced the ordering never enters the comparison, so no claim about
    one is made here.

    Nothing else is asserted, deliberately. The endpoint's other sort
    behaviours are recorded by the test below, where a change in any of
    them reports as itself instead of failing this prerequisite over a
    contract paging does not consume.

    Order numbers are compared behind a named boolean and never rendered
    into assertion output.
    """
    ordering = _paging_probe_page(sandbox_client, sandbox_portfolio_id, page_offset=1)
    ordering_again = _paging_probe_page(
        sandbox_client, sandbox_portfolio_id, page_offset=1
    )

    if len(ordering.items) < 2:
        pytest.skip("Too few orders in the sandbox portfolio to observe an ordering")
    if _has_tied_numbers(ordering):
        pytest.skip("Duplicate order numbers in the window: the ordering is not total")

    the_ordering_is_reproducible = _numbers(ordering) == _numbers(ordering_again)

    assert the_ordering_is_reproducible, (
        "Two identical requests returned different orders, so the paging probe's "
        "positional comparison has no reproducible ordering to rest on"
    )


def test_how_the_endpoint_treats_its_sort_parameters(
    sandbox_client: SmartbrokerClient, sandbox_portfolio_id: str
) -> None:
    """Records the endpoint's sort behaviour; the paging probe consumes none of it.

    Kept apart from the prerequisite above for that reason: a vendor that
    started rejecting unknown columns, or a dataset where two columns
    happen to agree on the first window, is a finding about this
    endpoint — not a reason to call the paging evidence unsound.

    Three observations, each on its own terms:

    - An unrecognised column reproduces the unsorted order, so the
      endpoint *silently ignores* a sort column it does not know and
      still answers 200. A caller cannot read an applied sort out of the
      status.
    - Ascending by ``NUMBER`` and by ``ISIN`` disagree under a fixed
      direction, so ``sortColumns`` reaches the sort for at least one
      recognised column. Which of the two moved is not inferred: a
      server honouring ``NUMBER`` and one whose default order simply
      *is* number-ascending answer every comparison available here
      identically, so attributing the change to a named column would be
      a guess that fails against a compliant vendor.
    - Ascending and descending disagree, so ``sortDirection`` is applied.

    Deliberately not asserted: that the returned numbers are ascending by
    any collation this test picks. The order number is a vendor-formatted
    string and the server's collation is unspecified, so such an
    assertion would test this test's assumptions rather than the vendor.
    """
    unsorted = _page(sandbox_client, sandbox_portfolio_id, page_offset=1)
    if len(unsorted.items) < 2:
        pytest.skip("Too few orders in the sandbox portfolio to observe an ordering")

    ignored = _page(
        sandbox_client,
        sandbox_portfolio_id,
        page_offset=1,
        columns=[_UNRECOGNISED_COLUMN],
    )
    ascending = _page(
        sandbox_client, sandbox_portfolio_id, page_offset=1, columns=["NUMBER"]
    )
    descending = _page(
        sandbox_client,
        sandbox_portfolio_id,
        page_offset=1,
        columns=["NUMBER"],
        direction=SortDirection.DESC,
    )
    by_another_column = _page(
        sandbox_client, sandbox_portfolio_id, page_offset=1, columns=[_OTHER_COLUMN]
    )

    unrecognised_column_is_ignored = _numbers(ignored) == _numbers(unsorted)
    the_column_changes_the_order = _numbers(ascending) != _numbers(by_another_column)
    the_direction_changes_the_order = _numbers(ascending) != _numbers(descending)

    assert unrecognised_column_is_ignored, (
        f"Sorting by {_UNRECOGNISED_COLUMN} did not reproduce the unsorted order, "
        "so this endpoint no longer ignores an unrecognised sort column"
    )
    assert the_column_changes_the_order, (
        f"Ascending by NUMBER and by {_OTHER_COLUMN} returned the same rows, so "
        "sortColumns reaches the sort for neither recognised column"
    )
    assert the_direction_changes_the_order, (
        "Ascending and descending returned the same rows, so sortDirection is "
        "not being applied"
    )


def test_order_list_page_offset_counts_rows_not_pages(
    sandbox_client: SmartbrokerClient, sandbox_portfolio_id: str
) -> None:
    """Consecutive offsets overlap; the true next page is ``1 + page_size``.

    An exhaustion loop that treats the offset as a page number re-reads
    rows it has already yielded and terminates having covered a prefix of
    the result set — which is what ``orders.iter_all`` did until #666.
    Asserts the cursor semantics rather than that defect: the defect's own
    regression is the drain probe below, and a test pinning the broken walk
    would have to fail to be honest.

    Every row this indexes is guarded first. A portfolio holding exactly
    ``_PAGE_SIZE`` orders has enough rows to fill the first page and none
    at the next window, which is too little data to establish the claim —
    a data-dependent skip says that, where an ``IndexError`` would report
    it as an unrelated failure.

    Duplicate order numbers inside a compared window are also a skip.
    Partial executions can put more than one row under a single order
    number, and tied rows are ordered arbitrarily, so the ordering could
    differ between the three requests and the positional comparison would
    no longer isolate ``pageOffset``.

    The requested sort is here to make the ordering reproducible across
    those three requests, which the probe above witnesses directly. It is
    not a claim that ``NUMBER`` is the key the server sorts on.
    """
    first = _paging_probe_page(sandbox_client, sandbox_portfolio_id, page_offset=1)
    second = _paging_probe_page(sandbox_client, sandbox_portfolio_id, page_offset=2)
    next_page = _paging_probe_page(
        sandbox_client, sandbox_portfolio_id, page_offset=1 + _PAGE_SIZE
    )

    first_ids = _ids(first)
    if len(first_ids) < 2 or not _ids(second) or not _ids(next_page):
        pytest.skip("Too few orders in the sandbox portfolio to page through")
    if _has_tied_numbers(first) or _has_tied_numbers(second):
        pytest.skip("Duplicate order numbers in the window: the ordering is not total")

    overlaps_by_one_row = _ids(second)[0] == first_ids[1]
    next_window_is_disjoint = _ids(next_page)[0] not in first_ids

    assert overlaps_by_one_row, (
        "Offset 2 did not begin at offset 1's second row, so pageOffset is "
        "not the row cursor recorded in documentation_issues.md"
    )
    assert next_window_is_disjoint, (
        f"Offset {1 + _PAGE_SIZE} returned a row already in the first page, "
        "so a walk advancing by page size would re-read rows"
    )


def test_iter_all_yields_every_order_in_the_portfolio_exactly_once(
    sandbox_client: SmartbrokerClient, sandbox_portfolio_id: str
) -> None:
    """Drain the whole portfolio and compare against the server's own count.

    This is the check that would have caught #664. The unit tier pins the
    offset sequence against a stub that was written from this endpoint's
    measured behaviour; only a live drain can say the measurement still
    holds.

    The three failure modes are deliberately not collapsed into one
    assertion, because they are not the same news:

    * A duplicate emission is the defect's own signature — 594 of them
      against 667 orders. It cannot be produced by anything happening in
      the portfolio while the walk runs, so it is asserted outright.
    * A total that is absent is a vendor contract change. ``iter_all``
      terminates on it, so losing it silently costs the walk its stopping
      condition — worth a failure, not a skip.
    * A total that moves between the two reads means the portfolio changed
      under the walk. The readonly and mutating tiers may share a
      portfolio, so a second operator can cause this. A skip says that;
      an assertion would report it as a paging defect.
    """
    reported_before = _reported_total(sandbox_client, sandbox_portfolio_id)
    if reported_before is None:
        pytest.fail(
            "The order list reported no total, so iter_all has no stopping "
            "condition and this probe has nothing to compare against"
        )

    walked = list(
        sandbox_client.orders.iter_all(
            sandbox_portfolio_id,
            scope=OrderStateScope.ALL,
            filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
            page_size=_ITER_ALL_PAGE_SIZE,
        )
    )
    emitted = len(walked)
    distinct = len({order.id for order in walked})

    assert emitted == distinct, (
        f"iter_all emitted {emitted} orders of which {distinct} were distinct, "
        "so the walk is re-reading rows it has already yielded"
    )

    if _reported_total(sandbox_client, sandbox_portfolio_id) != reported_before:
        pytest.skip("The portfolio's order count changed during the walk")
    assert distinct == reported_before, (
        f"iter_all yielded {distinct} orders but the endpoint reports "
        f"{reported_before}, so the walk covered a prefix of the result set"
    )


def _reported_total(client: SmartbrokerClient, portfolio_id: str) -> int | None:
    """Return the endpoint's own count of the portfolio's orders."""
    return _page(client, portfolio_id, page_offset=1).total


def _page(
    client: SmartbrokerClient,
    portfolio_id: str,
    *,
    page_offset: int,
    columns: list[str] | None = None,
    direction: SortDirection = SortDirection.ASC,
) -> Orders:
    """Return one page of orders, optionally under a requested sort.

    Omitting ``columns`` leaves ``sortColumns`` off the request entirely,
    which is what makes the default order observable as itself.
    """
    return client.orders.list(
        portfolio_id,
        scope=OrderStateScope.ALL,
        filters=OrderListFilters(
            order_direction=OrderDirectionFilter.ALL,
            paging=Paging(page_offset=page_offset, page_size=_PAGE_SIZE),
            sort_columns=columns,
            sort_direction=direction,
        ),
    )


def _paging_probe_page(
    client: SmartbrokerClient, portfolio_id: str, *, page_offset: int
) -> Orders:
    """Issue the request the paging probe pages with.

    Shared with the reproducibility prerequisite so that "the same
    request twice" is enforced by construction rather than by two call
    sites agreeing to stay in step.
    """
    return _page(
        client, portfolio_id, page_offset=page_offset, columns=[_PAGING_COLUMN]
    )


def _ids(result: Orders) -> list[int]:
    """Return the page's internal order ids, for positional comparison only.

    Never rendered into assertion output; callers compare them behind a
    named boolean.
    """
    return [order.id for order in result.items]


def _numbers(result: Orders) -> list[str]:
    """Return the page's order numbers, compared behind named booleans only."""
    return [order.number for order in result.items]


def _has_tied_numbers(result: Orders) -> bool:
    numbers = _numbers(result)
    return len(set(numbers)) != len(numbers)

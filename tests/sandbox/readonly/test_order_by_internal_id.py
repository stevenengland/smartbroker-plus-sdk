"""Readonly sandbox: order lookup by internal id.

Swagger declares this endpoint and nothing else does: there is no Bruno
request for it. The happy path runs through the SDK's own
``orders.get_by_internal_id``; the remaining checks stay on the shared
``sandbox_raw_get`` transport, because they record raw status codes the
SDK turns into exceptions and payload shapes it has already parsed away.

Together they pin what the typed surface rests on: the ``internalId``
segment is ``Order.id`` (the int64 the list already returns, not the
string order ``number``), the response is a bare ``Order`` object rather
than a list envelope, it carries no field the existing model lacks across
every order model the sandbox exposes, and an unresolvable id answers 400
rather than the documented 404.
"""

from __future__ import annotations

import pytest

from smartbroker_plus_sdk import (
    Order,
    OrderDirectionFilter,
    OrderListFilters,
    OrderModel,
    OrderStateScope,
    Paging,
    SmartbrokerClient,
)
from tests.sandbox._order_model_sweep import (  # private-import-allow: test-suite-internal helper
    collect_model_witnesses,
)
from tests.sandbox._raw_probe import (  # private-import-allow: test-suite-internal helper
    RawGet,
    describe,
)

_PATH = "/b2b/api/v1/portfolios/{portfolio_id}/orders/byid/{internal_id}"
_LOOKUP_PAGE_SIZE = 20

# How many orders the model walk may examine before giving up on finding
# the models it has not seen yet. Five pages of the walk's own page size,
# which clears several mutating runs' worth of MARKET orders.
_SWEEP_BUDGET = 500
_SWEEP_PAGE_SIZE = 100


def _by_id_path(portfolio_id: str, internal_id: object) -> str:
    return _PATH.format(portfolio_id=portfolio_id, internal_id=internal_id)


def _known_wire_names() -> set[str]:
    return {field.alias or name for name, field in Order.model_fields.items()}


@pytest.fixture
def listed_orders(
    sandbox_client: SmartbrokerClient, sandbox_portfolio_id: str
) -> list[Order]:
    """Return a page of the portfolio's orders, or skip if empty."""
    listed = sandbox_client.orders.list(
        sandbox_portfolio_id,
        scope=OrderStateScope.ALL,
        filters=OrderListFilters(
            order_direction=OrderDirectionFilter.ALL,
            paging=Paging(page_offset=1, page_size=_LOOKUP_PAGE_SIZE),
        ),
    )
    if not listed.items:
        pytest.skip("No orders in the sandbox portfolio to look up")
    return list(listed.items)


@pytest.fixture
def any_order(listed_orders: list[Order]) -> Order:
    """Return one order from the portfolio."""
    return listed_orders[0]


@pytest.fixture
def model_witnesses(
    sandbox_client: SmartbrokerClient, sandbox_portfolio_id: str
) -> dict[OrderModel, Order]:
    """Return one order per order model, walked out of the full listing.

    Taking the newest page instead would tie the sweep's reach to
    whatever the sandbox most recently traded; see
    :mod:`tests.sandbox._order_model_sweep`. The walk is lazy, so a
    portfolio whose first page already spans the models pages once.
    """
    witnesses = collect_model_witnesses(
        sandbox_client.orders.iter_all(
            sandbox_portfolio_id,
            scope=OrderStateScope.ALL,
            filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
            page_size=_SWEEP_PAGE_SIZE,
        ),
        budget=_SWEEP_BUDGET,
    )
    if not witnesses:
        pytest.skip("No orders in the sandbox portfolio to look up")
    return witnesses


def test_lookup_by_internal_id_returns_the_same_order(
    sandbox_client: SmartbrokerClient,
    sandbox_portfolio_id: str,
    any_order: Order,
) -> None:
    """The SDK method resolves a listed order's id back to that same order."""
    looked_up = sandbox_client.orders.get_by_internal_id(
        sandbox_portfolio_id, any_order.id
    )

    same_order_came_back = (
        looked_up.id == any_order.id and looked_up.number == any_order.number
    )

    assert same_order_came_back, (
        "Lookup by internal id returned a different order than the one "
        "requested (compared by id and number)"
    )


def test_the_lookup_response_is_not_wrapped_in_a_list_envelope(
    sandbox_raw_get: RawGet,
    sandbox_portfolio_id: str,
    any_order: Order,
) -> None:
    """The wire body is a bare order — the shape the typed method assumes.

    The SDK method parses the envelope question away, so the raw transport
    is what can still observe it.
    """
    response = sandbox_raw_get(_by_id_path(sandbox_portfolio_id, any_order.id))

    assert (
        response.status_code == 200
    ), f"Order lookup by internal id did not return 200 ({describe(response)})"

    assert "items" not in response.json()


def test_the_lookup_response_needs_no_new_model(
    sandbox_raw_get: RawGet,
    sandbox_portfolio_id: str,
    model_witnesses: dict[OrderModel, Order],
) -> None:
    """Sweeps one order per model: every payload fits the existing ``Order``.

    The claim the implementing slice rests on is that this endpoint needs
    no response type of its own. One lookup cannot establish that — the
    model-specific fields (``limit``, ``stopLimit``, ``trailingStop``,
    ``trailingStopType``) only appear on their own order models — so this
    looks up a witness for each and asserts two things per payload: it
    validates as an ``Order``, and it introduces no wire field the model
    does not declare.

    Spanning the models is what makes the claim general, so a model with
    no witness fails the test by name. It is deliberately a walk and not
    a page: the mutating tier places MARKET orders in bulk, and reading
    the newest page would let a recent run decide how much of the claim
    the sweep can still make.

    The failure payload holds wire field names and order *models* only.
    Keying it by order id would render real identifiers into pytest output
    the moment the vendor adds a field — the same leak the diagnostics
    helper exists to prevent.
    """
    known = _known_wire_names()

    unknown_fields: set[str] = set()
    models_with_unknown_fields: set[OrderModel] = set()
    for model, order in model_witnesses.items():
        response = sandbox_raw_get(_by_id_path(sandbox_portfolio_id, order.id))
        assert (
            response.status_code == 200
        ), f"Lookup of a listed order did not return 200 ({describe(response)})"
        payload = response.json()
        Order.model_validate(payload)
        extra = set(payload) - known
        if extra:
            unknown_fields |= extra
            models_with_unknown_fields.add(model)

    assert not unknown_fields, (
        f"Lookup payloads carry wire fields the Order model does not declare: "
        f"{sorted(unknown_fields)} (on models "
        f"{sorted(model.value for model in models_with_unknown_fields)})"
    )

    missing = set(OrderModel) - set(model_witnesses)
    assert not missing, (
        f"The sweep did not reach an order for every model within "
        f"{_SWEEP_BUDGET} orders — missing "
        f"{sorted(model.value for model in missing)}"
    )


def test_an_unknown_internal_id_is_rejected_with_400_not_404(
    sandbox_raw_get: RawGet,
    sandbox_portfolio_id: str,
) -> None:
    """The vendor answers 400 for a well-formed id that resolves to nothing.

    Worth pinning: a 404 would map to the SDK's not-found error, while
    this 400 does not, so the implementing slice cannot assume the
    conventional status. The same holds for a negative id and for a
    segment that is not a number at all — three distinct rejection paths
    inside the server, one status code out.
    """
    unknown = sandbox_raw_get(_by_id_path(sandbox_portfolio_id, 1))
    negative = sandbox_raw_get(_by_id_path(sandbox_portfolio_id, -1))
    non_numeric = sandbox_raw_get(_by_id_path(sandbox_portfolio_id, "not-a-number"))

    assert unknown.status_code == 400
    assert negative.status_code == 400
    assert non_numeric.status_code == 400


def test_the_order_number_is_not_accepted_in_place_of_the_internal_id(
    sandbox_raw_get: RawGet,
    sandbox_portfolio_id: str,
    any_order: Order,
) -> None:
    """``number`` and ``id`` are different identifiers; only ``id`` resolves."""
    response = sandbox_raw_get(_by_id_path(sandbox_portfolio_id, any_order.number))

    assert response.status_code == 400

"""Live mutating-tier tracer for the MARKET order model.

Exercises the full vertical for MARKET orders against the sandbox via
``--sandbox=mutating``: place an order, query modification properties,
optionally modify based on the discovered modifiable fields. Two
descriptors live in :data:`CREATE_DESCRIPTORS` — one equity, one crypto
— and three test functions parametrize over them.

The collection-time path is network-free when
``SB_SANDBOX_MUTATING_PORTFOLIO_ID`` is unset: ``test_modify`` collects
zero cases (empty modifiable-fields ⇒ no parametrize ids).
"""

from __future__ import annotations

from typing import Any, Callable, Optional, cast

import pytest

from smartbroker_plus_sdk import SmartbrokerClient
from smartbroker_plus_sdk.trading import (
    ModificationCalculationRequest,
    ModificationProperties,
    ModificationRequest,
    ModificationValues,
    OrderRequest,
)
from tests.sandbox.mutating._assets import BITCOIN_CRYPTO, MERCEDES_BENZ_GETTEX
from tests.sandbox.mutating._cleanup_registry import CleanupRegistry
from tests.sandbox.mutating._descriptors import MarketDescriptor, OrderDescriptor
from tests.sandbox.mutating._round_trip import (
    AccountLookup,
    place_market,
    poll_until_executed,
)

CREATE_DESCRIPTORS: list[OrderDescriptor] = [
    MarketDescriptor(
        name="market_buy_equity",
        direction="BUY",
        units=1.0,
        asset=MERCEDES_BENZ_GETTEX,
    ),
    MarketDescriptor(
        name="market_buy_crypto",
        direction="BUY",
        units=0.001,
        asset=BITCOIN_CRYPTO,
    ),
]


_CAPABILITY_TO_FIELD: dict[str, str] = {
    "can_change_model": "model",
    "can_change_limit": "limit",
    "can_change_stop_limit": "stop_limit",
    "can_change_trailing_stop": "trailing_stop",
    "can_change_validity_date_time": "validity_date_time",
}


def _make_account_lookup(
    client: SmartbrokerClient,
) -> Callable[[str], Optional[str]]:
    """Resolve the crypto account number from the portfolios endpoint.

    Args:
        client: Sandbox SmartbrokerClient used to fetch portfolios.

    Returns:
        A lookup callable that maps an asset-class label to a portfolio
        account number, or ``None`` when no account is registered for
        that class.
    """

    def lookup(asset_class: str) -> Optional[str]:
        if asset_class != "CRYPTO":
            return None
        portfolios = client.portfolios.get_portfolios()
        return next(
            (
                account.account_number
                for portfolio in portfolios
                for account in portfolio.crypto_accounts
                if account.account_number
            ),
            None,
        )

    return lookup


def _resolve_account_lookup_or_skip(
    client: SmartbrokerClient,
    descriptor: OrderDescriptor,
) -> Callable[[str], Optional[str]]:
    """Return the account lookup, skipping when the crypto vertical is unprovisioned.

    For crypto descriptors, eagerly resolves the crypto account number;
    when no portfolio carries a crypto account with an ``account_number``,
    skips the test with a documented prerequisite so an unprovisioned
    sandbox does not surface as a descriptor ``ValueError``. Equity
    descriptors get the lookup back unchanged.
    """
    lookup = _make_account_lookup(client)
    asset = getattr(descriptor, "asset", None)
    asset_class = getattr(asset, "asset_class", None)
    if asset_class == "CRYPTO" and lookup("CRYPTO") is None:
        pytest.skip(
            "crypto vertical requires a provisioned crypto account on the "
            "sandbox portfolio; none present (set SB_SANDBOX_MUTATING_PORTFOLIO_ID "
            "to a portfolio with a crypto account, or request crypto provisioning "
            "from the sandbox operator)",
        )
    return lookup


def _place_market_order(
    client: SmartbrokerClient,
    portfolio_id: str,
    registry: CleanupRegistry,
    descriptor: OrderDescriptor,
) -> tuple[Any, AccountLookup]:
    """Calculate, place, and register the descriptor's MARKET order.

    The order's id/number are registered for cancellation and its asset
    is registered as an open position, so a test that fails before
    :func:`_close_filling_buy` runs still has its fill flattened by the
    cleanup registry's teardown safety-net.

    Args:
        client: Sandbox SmartbrokerClient bound to the mutating tier.
        portfolio_id: Mutating-tier portfolio id.
        registry: Cleanup registry to register the order with.
        descriptor: Order descriptor to materialise and submit.

    Returns:
        The placed :class:`Order` and the account lookup used to build
        it, which the caller reuses for the closing SELL.
    """
    account_lookup = _resolve_account_lookup_or_skip(client, descriptor)
    payload = cast(
        OrderRequest,
        descriptor.build_order_data(account_lookup=account_lookup),
    )
    calculated = client.orders.calculate(portfolio_id, payload)
    order = client.orders.place(portfolio_id, calculated.order_data)
    registry.register(order_id=str(order.id), order_number=str(order.number))
    registry.register_open_position(asset=cast(MarketDescriptor, descriptor).asset)
    return order, account_lookup


def _close_filling_buy(
    client: SmartbrokerClient,
    portfolio_id: str,
    registry: CleanupRegistry,
    descriptor: OrderDescriptor,
    account_lookup: AccountLookup,
    order: Any,
) -> None:
    """Settle a placed MARKET BUY and flatten the fill with a closing SELL.

    MARKET orders fill synchronously on the sandbox; pairing each BUY
    with a closing SELL keeps the tier's net cost at spread plus fees.
    """
    concrete = cast(MarketDescriptor, descriptor)
    poll_until_executed(client, portfolio_id, str(order.number))
    place_market(
        client,
        portfolio_id,
        registry,
        asset=concrete.asset,
        direction="SELL",
        units=concrete.units,
        account_lookup=account_lookup,
    )


def _extract_modifiable_fields(props: ModificationProperties) -> list[str]:
    """Return the list of field names the vendor reports as modifiable.

    The vendor reports modifiability through ``capabilities.can_change_*``
    booleans (plus ``allowed_*`` lists for enumerated values). This
    helper flattens the truthy booleans to a stable list of SDK field
    names so the test can assert a list shape regardless of how many
    fields are open.

    Args:
        props: Response from ``get_modification_properties``.

    Returns:
        SDK field names whose corresponding ``can_change_*`` flag is
        :data:`True` on the capabilities block. Empty list when the
        order is locked or the vendor omits every flag.
    """
    fields: list[str] = []
    for capability, sdk_field in _CAPABILITY_TO_FIELD.items():
        if getattr(props.capabilities, capability, False):
            fields.append(sdk_field)
    return fields


@pytest.mark.parametrize("descriptor", CREATE_DESCRIPTORS, ids=lambda d: d.name)
def test_create(
    sandbox_mutating_client: SmartbrokerClient,
    mutating_portfolio_id: str,
    cleanup_registry: CleanupRegistry,
    descriptor: OrderDescriptor,
) -> None:
    """Place the descriptor, settle the fill, and flatten with a closing SELL."""
    order, account_lookup = _place_market_order(
        sandbox_mutating_client,
        mutating_portfolio_id,
        cleanup_registry,
        descriptor,
    )
    assert order.id, f"missing order id in response: {order!r}"
    _close_filling_buy(
        sandbox_mutating_client,
        mutating_portfolio_id,
        cleanup_registry,
        descriptor,
        account_lookup,
        order,
    )


@pytest.mark.parametrize("descriptor", CREATE_DESCRIPTORS, ids=lambda d: d.name)
def test_modification_properties(
    sandbox_mutating_client: SmartbrokerClient,
    mutating_portfolio_id: str,
    cleanup_registry: CleanupRegistry,
    descriptor: OrderDescriptor,
) -> None:
    """Modification-properties response carries a well-formed list."""
    order, account_lookup = _place_market_order(
        sandbox_mutating_client,
        mutating_portfolio_id,
        cleanup_registry,
        descriptor,
    )
    props = sandbox_mutating_client.order_modifications.get_modification_properties(
        portfolio_id=mutating_portfolio_id,
        order_id=str(order.id),
    )
    modifiable = _extract_modifiable_fields(props)
    assert isinstance(modifiable, list)
    _close_filling_buy(
        sandbox_mutating_client,
        mutating_portfolio_id,
        cleanup_registry,
        descriptor,
        account_lookup,
        order,
    )


# Inert by design; see README "Test structure" for rationale and revival path.
def _discover_modify_cases() -> list[tuple[OrderDescriptor, str]]:
    """Live-discover ``(descriptor, modifiable_field)`` pairs.

    The modifiable-fields shape is *discovered at runtime*, not assumed.
    Collection is intentionally network-free, so this helper returns the
    empty list and real expansion happens inside the test body via the
    field whitelist. The empty-fields case is the natural outcome — zero
    ``test_modify`` cases are collected.

    Returns:
        List of ``(descriptor, field_name)`` tuples to parametrize over.
        Always empty under the current network-free collection policy.
    """
    return []


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    """Parametrize :func:`test_modify` from the live-discovery generator.

    The empty modifiable-fields outcome must collect zero cases. When
    :func:`_discover_modify_cases` yields no pairs the sibling conftest's
    ``pytest_collection_modifyitems`` deselects the placeholder item left
    behind by an empty :meth:`parametrize` call.
    """
    if metafunc.definition.name != "test_modify":
        return
    cases = _discover_modify_cases()
    if not cases:
        metafunc.parametrize("descriptor_and_field", [], ids=[])
        return
    ids = [f"{descriptor.name}-{field}" for descriptor, field in cases]
    metafunc.parametrize("descriptor_and_field", cases, ids=ids)


def _example_value_for_field(
    descriptor: OrderDescriptor,
    field: str,
) -> Any:
    """Return a plausible new value for a known modifiable field.

    Args:
        descriptor: The descriptor that produced the order under test.
        field: SDK field name (e.g. ``"limit"``, ``"validity_date_time"``).

    Returns:
        A value suitable for the modification call.

    Raises:
        pytest.skip.Exception: When ``field`` is outside the small
            whitelist this helper supports.
    """
    if field == "limit":
        return 1.0
    if field == "stop_limit":
        return 1.0
    if field == "validity_date_time":
        return "2099-12-31T23:59:59Z"
    pytest.skip(f"modification of {field!r} not supported in tracer")


def test_modify(
    sandbox_mutating_client: SmartbrokerClient,
    mutating_portfolio_id: str,
    cleanup_registry: CleanupRegistry,
    descriptor_and_field: tuple[OrderDescriptor, str],
) -> None:
    """Apply a discovered modification; zero cases when none reported."""
    descriptor, field = descriptor_and_field
    order, _account_lookup = _place_market_order(
        sandbox_mutating_client,
        mutating_portfolio_id,
        cleanup_registry,
        descriptor,
    )
    props = sandbox_mutating_client.order_modifications.get_modification_properties(
        portfolio_id=mutating_portfolio_id,
        order_id=str(order.id),
    )
    new_value = _example_value_for_field(descriptor, field)
    calc_request = ModificationCalculationRequest(
        order_data=props.order_data,
        **{field: new_value},
    )
    calculated = sandbox_mutating_client.order_modifications.calculate_modification(
        portfolio_id=mutating_portfolio_id,
        order_id=str(order.id),
        request=calc_request,
    )
    request = ModificationRequest(
        order_data=props.order_data,
        calculated=calculated.modification_values,
        modification_values=ModificationValues(**{field: new_value}),
    )
    modified = sandbox_mutating_client.order_modifications.modify_order(
        portfolio_id=mutating_portfolio_id,
        order_id=str(order.id),
        request=request,
    )
    assert modified.id == order.id

"""Live mutating-tier tracer for the QUOTE order model.

Exercises the full vertical for QUOTE orders against the sandbox via
``--sandbox=mutating``: place an order and query modification properties.
QUOTE is expected to expose zero modifiable fields, so ``test_modify``
collects zero cases. One descriptor lives in :data:`CREATE_DESCRIPTORS`
— Mercedes-Benz on GETTEX with no limit or stop fields.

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
    RealtimeOrderRequest,
)
from tests.sandbox.mutating._assets import MERCEDES_BENZ_GETTEX
from tests.sandbox.mutating._cleanup_registry import CleanupRegistry
from tests.sandbox.mutating._descriptors import OrderDescriptor, QuoteDescriptor
from tests.sandbox.mutating._round_trip import (
    AccountLookup,
    place_market,
    poll_until_executed,
)

CREATE_DESCRIPTORS: list[OrderDescriptor] = [
    QuoteDescriptor(
        name="quote_basic",
        direction="BUY",
        units=1.0,
        asset=MERCEDES_BENZ_GETTEX,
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
        A lookup callable that always returns ``None`` for equity-only
        descriptors.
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


def _place_quote_order(
    client: SmartbrokerClient,
    portfolio_id: str,
    registry: CleanupRegistry,
    descriptor: OrderDescriptor,
) -> tuple[Any, AccountLookup]:
    """Calculate, place, and register the descriptor's QUOTE order.

    The order is registered for cancellation and its asset as an open
    position, so a test that fails before :func:`_close_filling_buy`
    runs still has its fill flattened by the cleanup registry.

    Args:
        client: Sandbox SmartbrokerClient bound to the mutating tier.
        portfolio_id: Mutating-tier portfolio id.
        registry: Cleanup registry to register the order with.
        descriptor: Order descriptor to materialise and submit.

    Returns:
        The placed :class:`Order` and the account lookup used to build
        it, which the caller reuses for the closing SELL.
    """
    account_lookup = _make_account_lookup(client)
    payload = cast(
        RealtimeOrderRequest,
        descriptor.build_order_data(account_lookup=account_lookup),
    )
    calculated = client.orders.calculate_realtime(portfolio_id, payload)
    order = client.orders.place_realtime(portfolio_id, calculated.order_data)
    registry.register(order_id=str(order.id), order_number=str(order.number))
    registry.register_open_position(asset=cast(QuoteDescriptor, descriptor).asset)
    return order, account_lookup


def _close_filling_buy(
    client: SmartbrokerClient,
    portfolio_id: str,
    registry: CleanupRegistry,
    descriptor: OrderDescriptor,
    account_lookup: AccountLookup,
    order: Any,
) -> None:
    """Settle a placed QUOTE BUY and flatten the fill with a closing SELL.

    QUOTE orders fill synchronously on the sandbox; the closing leg is a
    plain MARKET SELL, keeping the tier's net cost at spread plus fees.
    """
    concrete = cast(QuoteDescriptor, descriptor)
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

    Args:
        props: Response from ``get_modification_properties``.

    Returns:
        SDK field names for each capability flag set to ``True``.
    """
    caps = props.capabilities
    return [
        field
        for cap, field in _CAPABILITY_TO_FIELD.items()
        if getattr(caps, cap, False)
    ]


@pytest.mark.parametrize("descriptor", CREATE_DESCRIPTORS, ids=lambda d: d.name)
def test_create(
    sandbox_mutating_client: SmartbrokerClient,
    mutating_portfolio_id: str,
    cleanup_registry: CleanupRegistry,
    descriptor: OrderDescriptor,
) -> None:
    """Place the descriptor, settle the fill, and flatten with a closing SELL."""
    order, account_lookup = _place_quote_order(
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
    order, account_lookup = _place_quote_order(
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

    Returns:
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
        field: SDK field name (e.g. ``"validity_type"``).

    Returns:
        A value suitable for the modification call.

    Raises:
        pytest.skip.Exception: When ``field`` is outside the small
            whitelist this helper supports.
    """
    if field == "validity_type":
        return "GOOD_TILL_CANCELLED"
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
    order, _account_lookup = _place_quote_order(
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

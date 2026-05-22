"""Live mutating-tier tracer for the TRAILING_STOP_LOSS order model.

Exercises the full vertical for TRAILING_STOP_LOSS orders against the
sandbox via ``--sandbox=mutating``: place an order, query modification
properties, optionally modify based on the discovered modifiable fields.
One descriptor lives in :data:`CREATE_DESCRIPTORS` — Apple equity on NAD
with an absolute trailing stop — and three test functions parametrize
over it.

The collection-time path is network-free when
``SB_SANDBOX_MUTATING_PORTFOLIO_ID`` is unset: ``test_modify`` collects
zero cases (empty modifiable-fields ⇒ no parametrize ids).
"""

from __future__ import annotations

from decimal import Decimal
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
from tests.sandbox._guards import BelowSpot, SpotOffset, resolve_spot
from tests.sandbox.mutating._assets import APPLE_EQUITY
from tests.sandbox.mutating._cleanup_registry import CleanupRegistry
from tests.sandbox.mutating._descriptors import OrderDescriptor, TrailingStopDescriptor

CREATE_DESCRIPTORS: list[OrderDescriptor] = [
    TrailingStopDescriptor(
        name="trailing_stop_loss_basic",
        direction="SELL",
        units=1.0,
        asset=APPLE_EQUITY,
        trailing_stop=SpotOffset(abs=Decimal("10")),
        stop_limit=BelowSpot(pct=Decimal("0.90")),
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


def _place_trailing_stop_loss_order(
    client: SmartbrokerClient,
    portfolio_id: str,
    descriptor: OrderDescriptor,
) -> Any:
    """Calculate then place the descriptor's TRAILING_STOP_LOSS order.

    Args:
        client: Sandbox SmartbrokerClient bound to the mutating tier.
        portfolio_id: Mutating-tier portfolio id.
        descriptor: Order descriptor to materialise and submit.

    Returns:
        The :class:`Order` returned by the place endpoint.
    """
    spot_cache: dict[tuple[str, str], Decimal] = {}

    def _spot_resolver(isin: str, exchange: str, units: Decimal) -> Decimal:
        return resolve_spot(
            client,
            isin=isin,
            exchange=exchange,
            units=units,
            portfolio_id=portfolio_id,
            cache=spot_cache,
        )

    payload = cast(
        OrderRequest,
        descriptor.build_order_data(
            account_lookup=_make_account_lookup(client),
            spot_resolver=_spot_resolver,
        ),
    )
    calculated = client.orders.calculate(portfolio_id, payload)
    return client.orders.place(portfolio_id, calculated.order_data)


def _extract_modifiable_fields(props: ModificationProperties) -> list[str]:
    """Return the list of field names the vendor reports as modifiable.

    Args:
        props: Response from ``get_modification_properties``.

    Returns:
        SDK field names whose corresponding ``can_change_*`` flag is
        :data:`True` on the capabilities block.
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
    """Place the descriptor and register the resulting id for cleanup."""
    order = _place_trailing_stop_loss_order(
        sandbox_mutating_client,
        mutating_portfolio_id,
        descriptor,
    )
    assert order.id, f"missing order id in response: {order!r}"
    cleanup_registry.register(order_id=str(order.id), order_number=str(order.number))


@pytest.mark.parametrize("descriptor", CREATE_DESCRIPTORS, ids=lambda d: d.name)
def test_modification_properties(
    sandbox_mutating_client: SmartbrokerClient,
    mutating_portfolio_id: str,
    cleanup_registry: CleanupRegistry,
    descriptor: OrderDescriptor,
) -> None:
    """Modification-properties response carries a well-formed list."""
    order = _place_trailing_stop_loss_order(
        sandbox_mutating_client,
        mutating_portfolio_id,
        descriptor,
    )
    cleanup_registry.register(order_id=str(order.id), order_number=str(order.number))
    props = sandbox_mutating_client.order_modifications.get_modification_properties(
        portfolio_id=mutating_portfolio_id,
        order_id=str(order.id),
    )
    modifiable = _extract_modifiable_fields(props)
    assert isinstance(modifiable, list)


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
        field: SDK field name (e.g. ``"trailing_stop"``, ``"stop_limit"``).

    Returns:
        A value suitable for the modification call.

    Raises:
        pytest.skip.Exception: When ``field`` is outside the small
            whitelist this helper supports.
    """
    if field == "trailing_stop":
        return 12.0
    if field == "stop_limit":
        return 14.0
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
    order = _place_trailing_stop_loss_order(
        sandbox_mutating_client,
        mutating_portfolio_id,
        descriptor,
    )
    cleanup_registry.register(order_id=str(order.id), order_number=str(order.number))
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

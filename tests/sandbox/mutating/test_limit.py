"""Live mutating-tier tracer for the LIMIT order model.

Exercises the full vertical for LIMIT orders against the sandbox via
``--sandbox=mutating``: place an order, query modification properties,
optionally modify based on the discovered modifiable fields. One
descriptor lives in :data:`CREATE_DESCRIPTORS` — Mercedes-Benz on GETTEX
with a sub-market limit — and three test functions parametrize over it.

The collection-time path is network-free when
``SB_SANDBOX_MUTATING_PORTFOLIO_ID`` is unset: ``test_modify`` collects
zero cases (empty modifiable-fields ⇒ no parametrize ids).
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, Optional, cast

import pytest

from smartbroker_plus_sdk import SmartbrokerClient
from smartbroker_plus_sdk.trading import (
    ModificationCalculationRequest,
    ModificationProperties,
    ModificationRequest,
    ModificationValues,
    OrderRequest,
    ValidityType,
)
from .._guards import AboveSpot, BelowSpot, resolve_spot
from .._response_redactor import load_redaction_config, redact
from ._assets import MERCEDES_BENZ_GETTEX
from ._bracketing import bracket_resting_sell
from ._cleanup_registry import CleanupRegistry
from ._descriptors import LimitDescriptor, OrderDescriptor
from ._run_nudge import RunNudger

_LIMIT_SELL_CORPUS = (
    Path(__file__).resolve().parents[3]
    / "docs/api_official/captured_responses/limit/sell"
)
_REDACTION_CONFIG = Path(__file__).resolve().parents[1] / "_redaction.toml"

CREATE_DESCRIPTORS: list[OrderDescriptor] = [
    LimitDescriptor(
        name="limit_buy_basic",
        direction="BUY",
        units=1.0,
        asset=MERCEDES_BENZ_GETTEX,
        limit=BelowSpot(pct=Decimal("0.20")),
    ),
]

LIMIT_SELL_DESCRIPTOR = LimitDescriptor(
    name="limit_sell_basic",
    direction="SELL",
    units=1.0,
    asset=MERCEDES_BENZ_GETTEX,
    limit=AboveSpot(pct=Decimal("0.20")),
)

LIMIT_BUY_GTC_DESCRIPTOR = LimitDescriptor(
    name="limit_buy_gtc",
    direction="BUY",
    units=1.0,
    asset=MERCEDES_BENZ_GETTEX,
    limit=BelowSpot(pct=Decimal("0.20")),
    validity_type="GOOD_TILL_CANCELLED",
)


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


def _place_limit_order(
    client: SmartbrokerClient,
    portfolio_id: str,
    descriptor: OrderDescriptor,
    *,
    venue_open: bool,
) -> Any:
    """Calculate then place the descriptor's LIMIT order.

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
            allow_last_price=not venue_open,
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
    run_nudge: RunNudger,
    venue_open: bool,
) -> None:
    """Place the descriptor and register the resulting id for cleanup."""
    descriptor = run_nudge(descriptor)
    order = _place_limit_order(
        sandbox_mutating_client,
        mutating_portfolio_id,
        descriptor,
        venue_open=venue_open,
    )
    assert order.id, f"missing order id in response: {order!r}"
    cleanup_registry.register(order_id=str(order.id), order_number=str(order.number))


def test_limit_buy_gtc(
    sandbox_mutating_client: SmartbrokerClient,
    mutating_portfolio_id: str,
    cleanup_registry: CleanupRegistry,
    run_nudge: RunNudger,
    venue_open: bool,
) -> None:
    """Non-default GTC validity round-trips through a live LIMIT BUY.

    Places a sub-market resting BUY carrying
    ``validity_type=GOOD_TILL_CANCELLED`` (so it rests rather than
    executes), registers it for resting + cancel teardown (net-zero),
    and asserts the placed order echoes the GTC validity. Assert-only:
    no corpus capture (the ``limit/buy`` slot is the GFD basic).
    """
    order = _place_limit_order(
        sandbox_mutating_client,
        mutating_portfolio_id,
        run_nudge(LIMIT_BUY_GTC_DESCRIPTOR),
        venue_open=venue_open,
    )
    assert order.id, f"missing order id in response: {order!r}"
    cleanup_registry.register(order_id=str(order.id), order_number=str(order.number))
    assert order.validity_type == ValidityType.GOOD_TILL_CANCELLED


def test_limit_sell_basic(
    sandbox_mutating_client: SmartbrokerClient,
    mutating_portfolio_id: str,
    cleanup_registry: CleanupRegistry,
    run_nudge: RunNudger,
    require_open_venue: None,
) -> None:
    """Bracketed-SELL tracer: MARKET-BUY inventory → resting LIMIT SELL → cancel → flatten.

    Drives a live MBG@GETTEX cycle via
    :func:`tests.sandbox.mutating._bracketing.bracket_resting_sell`,
    which registers every placed order plus the BUY's open position
    with :class:`CleanupRegistry` so a mid-cycle failure still
    flattens the depot. A clean cycle returns :data:`None`.
    """
    spot_cache: dict[tuple[str, str], Decimal] = {}

    def _spot_resolver(isin: str, exchange: str, units: Decimal) -> Decimal:
        return resolve_spot(
            sandbox_mutating_client,
            isin=isin,
            exchange=exchange,
            units=units,
            portfolio_id=mutating_portfolio_id,
            cache=spot_cache,
        )

    failure = bracket_resting_sell(
        sandbox_mutating_client,
        mutating_portfolio_id,
        run_nudge(LIMIT_SELL_DESCRIPTOR),
        cleanup_registry,
        spot_resolver=_spot_resolver,
        account_lookup=_make_account_lookup(sandbox_mutating_client),
    )
    assert failure is None, f"bracket cycle failed: {failure!r}"

    expected_corpus = {
        "POST_calculate.json",
        "POST_place.json",
        "GET_modification-properties.json",
        "POST_calculate_modification.json",
        "POST_modify.json",
        "GET_modification-history.json",
    }
    present = {entry.name for entry in _LIMIT_SELL_CORPUS.iterdir() if entry.is_file()}
    missing = expected_corpus - present
    assert not missing, f"missing LIMIT SELL corpus files: {sorted(missing)}"

    redaction_config = load_redaction_config(_REDACTION_CONFIG)
    for filename in (
        "POST_calculate_modification.json",
        "POST_modify.json",
        "GET_modification-history.json",
    ):
        payload = json.loads(
            (_LIMIT_SELL_CORPUS / filename).read_text(encoding="utf-8")
        )
        assert (
            redact(payload, redaction_config) == payload
        ), f"{filename} still carries unredacted identifier fields"


@pytest.mark.parametrize("descriptor", CREATE_DESCRIPTORS, ids=lambda d: d.name)
def test_modification_properties(
    sandbox_mutating_client: SmartbrokerClient,
    mutating_portfolio_id: str,
    cleanup_registry: CleanupRegistry,
    descriptor: OrderDescriptor,
    run_nudge: RunNudger,
    venue_open: bool,
) -> None:
    """Modification-properties response carries a well-formed list."""
    descriptor = run_nudge(descriptor)
    order = _place_limit_order(
        sandbox_mutating_client,
        mutating_portfolio_id,
        descriptor,
        venue_open=venue_open,
    )
    cleanup_registry.register(order_id=str(order.id), order_number=str(order.number))
    props = sandbox_mutating_client.order_modifications.get_modification_properties(
        portfolio_id=mutating_portfolio_id,
        order_id=str(order.id),
    )
    modifiable = _extract_modifiable_fields(props)
    assert isinstance(modifiable, list)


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
        field: SDK field name (e.g. ``"limit"``, ``"validity_date_time"``).

    Returns:
        A value suitable for the modification call.

    Raises:
        pytest.skip.Exception: When ``field`` is outside the small
            whitelist this helper supports.
    """
    if field == "limit":
        return 151.0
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
    run_nudge: RunNudger,
    venue_open: bool,
) -> None:
    """Apply a discovered modification; zero cases when none reported."""
    descriptor, field = descriptor_and_field
    descriptor = run_nudge(descriptor)
    order = _place_limit_order(
        sandbox_mutating_client,
        mutating_portfolio_id,
        descriptor,
        venue_open=venue_open,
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

"""Live mutating-tier tracer for the TRAILING_STOP_LOSS order model.

Exercises the full vertical for TRAILING_STOP_LOSS orders against the
sandbox via ``--sandbox=mutating``: place an order, query modification
properties, optionally modify based on the discovered modifiable fields.
One descriptor lives in :data:`CREATE_DESCRIPTORS` — Mercedes-Benz on
GETTEX with an absolute trailing stop — and three test functions
parametrize over it.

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
)
from .._guards import BelowSpot, SpotOffset, resolve_spot
from .._response_redactor import load_redaction_config, redact
from ._assets import MERCEDES_BENZ_GETTEX
from ._bracketing import bracket_resting_sell
from ._cleanup_registry import CleanupRegistry
from ._descriptors import OrderDescriptor, TrailingStopDescriptor
from ._run_nudge import RunNudger
from ._round_trip import place_market, poll_until_executed

_TRAILING_STOP_LOSS_SELL_CORPUS = (
    Path(__file__).resolve().parents[3]
    / "docs/api_official/captured_responses/trailing_stop_loss/sell"
)
_REDACTION_CONFIG = Path(__file__).resolve().parents[1] / "_redaction.toml"

TRAILING_STOP_LOSS_SELL_DESCRIPTOR = TrailingStopDescriptor(
    name="trailing_stop_loss_sell_basic",
    direction="SELL",
    units=1.0,
    asset=MERCEDES_BENZ_GETTEX,
    trailing_stop=SpotOffset(pct=Decimal("0.10")),
    stop_limit=BelowSpot(pct=Decimal("0.20")),
)

CREATE_DESCRIPTORS: list[OrderDescriptor] = [TRAILING_STOP_LOSS_SELL_DESCRIPTOR]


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
    *,
    venue_open: bool,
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


def _acquire_inventory(
    client: SmartbrokerClient,
    portfolio_id: str,
    registry: CleanupRegistry,
    descriptor: OrderDescriptor,
) -> Callable[[str], Optional[str]]:
    """MARKET-BUY the inventory the resting SELL reserves, then settle it.

    A TRAILING_STOP_LOSS is SELL-only and reserves depot units on
    placement, so the tracer self-brackets: it buys the inventory
    first, polls the BUY to a fill, places the resting SELL under test,
    and later flattens. The BUY's position is registered so a mid-test
    failure is still recovered.

    Returns:
        The account lookup, reused to build the closing flatten SELL.
    """
    account_lookup = _make_account_lookup(client)
    concrete = cast(TrailingStopDescriptor, descriptor)
    buy = place_market(
        client,
        portfolio_id,
        registry,
        asset=concrete.asset,
        direction="BUY",
        units=concrete.units,
        account_lookup=account_lookup,
    )
    registry.register_open_position(asset=concrete.asset)
    poll_until_executed(client, portfolio_id, str(buy.number))
    return account_lookup


def _flatten_resting(
    client: SmartbrokerClient,
    portfolio_id: str,
    registry: CleanupRegistry,
    descriptor: OrderDescriptor,
    account_lookup: Callable[[str], Optional[str]],
    resting_order: Any,
) -> None:
    """Cancel the resting SELL under test, then flatten the bracket inventory."""
    concrete = cast(TrailingStopDescriptor, descriptor)
    client.orders.cancel(portfolio_id, str(resting_order.number))
    place_market(
        client,
        portfolio_id,
        registry,
        asset=concrete.asset,
        direction="SELL",
        units=concrete.units,
        account_lookup=account_lookup,
    )


@pytest.mark.xfail(
    reason=(
        "TRAILING_STOP_LOSS modify-stage capture vendor-blocked — the "
        "capabilities block reports canChangeTrailingStop: false and "
        "calculate-modification returns HTTP 400. Descriptor + tracer "
        "ship per PRD #423 Conventions but corpus regeneration is "
        "parked on the vendor. Strict=False so a vendor unblock flips "
        "this green without manual intervention. See #446."
    ),
    strict=False,
)
def test_trailing_stop_loss_sell_basic(
    sandbox_mutating_client: SmartbrokerClient,
    mutating_portfolio_id: str,
    cleanup_registry: CleanupRegistry,
    run_nudge: RunNudger,
    require_open_venue: None,
) -> None:
    """Bracketed-SELL tracer: MARKET-BUY inventory → resting TRAILING_STOP_LOSS SELL → cancel → flatten.

    Drives a live MBG@GETTEX cycle via
    :func:`tests.sandbox.mutating._bracketing.bracket_resting_sell`,
    which registers every placed order plus the BUY's open position
    with :class:`CleanupRegistry` so a mid-cycle failure still
    flattens the depot. A clean cycle returns :data:`None`.

    Marked ``xfail(strict=False)`` while the sandbox vendor returns
    HTTP 400 on ``calculate-modification`` for TRAILING_STOP_LOSS SELL
    (`canChangeTrailingStop: false` in the capabilities block) —
    separates a vendor regression from an SDK regression in CI. See
    #446.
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
        run_nudge(TRAILING_STOP_LOSS_SELL_DESCRIPTOR),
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
    }
    present = {
        entry.name
        for entry in _TRAILING_STOP_LOSS_SELL_CORPUS.iterdir()
        if entry.is_file()
    }
    missing = expected_corpus - present
    assert (
        not missing
    ), f"missing TRAILING_STOP_LOSS SELL corpus files: {sorted(missing)}"

    redaction_config = load_redaction_config(_REDACTION_CONFIG)
    for filename in ("POST_calculate_modification.json", "POST_modify.json"):
        payload = json.loads(
            (_TRAILING_STOP_LOSS_SELL_CORPUS / filename).read_text(encoding="utf-8")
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
    require_open_venue: None,
) -> None:
    """Modification-properties response carries a well-formed list.

    A TRAILING_STOP_LOSS is a SELL, so the resting order has to be
    backed by inventory a filling BUY acquires first — which a closed
    venue never settles.
    """
    descriptor = run_nudge(descriptor)
    account_lookup = _acquire_inventory(
        sandbox_mutating_client,
        mutating_portfolio_id,
        cleanup_registry,
        descriptor,
    )
    order = _place_trailing_stop_loss_order(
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
    _flatten_resting(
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
    run_nudge: RunNudger,
    venue_open: bool,
) -> None:
    """Apply a discovered modification; zero cases when none reported."""
    descriptor, field = descriptor_and_field
    descriptor = run_nudge(descriptor)
    order = _place_trailing_stop_loss_order(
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

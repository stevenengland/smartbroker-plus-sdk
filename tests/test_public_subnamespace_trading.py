"""Public-surface assertions for the smartbroker_plus_api.trading sub-namespace."""

import importlib

import pytest

EXPECTED_SYMBOLS = frozenset(
    {
        "OrderDirection",
        "OrderDirectionFilter",
        "OrderModel",
        "OrderState",
        "ValidityType",
        "TrailingStopType",
        "SortDirection",
        "OrderStateScope",
        "OrderListFilters",
        "PositionListFilters",
        "OrderRequest",
        "RealtimeOrderRequest",
        "Order",
        "Orders",
        "Fee",
        "CalculatedOrder",
        "CalculatedOrderRequest",
        "CalculatedRealtimeOrder",
        "CalculatedRealtimeOrderRequest",
        "CalculationResponse",
        "CalculationRealtimeResponse",
        "ModificationValues",
        "ModificationCapabilities",
        "ModificationProperties",
        "ModificationCalculationRequest",
        "CalculatedModificationValues",
        "CalculatedModificationValuesResponse",
        "ModificationHistoryEntry",
        "ModificationHistory",
        "ModificationRequest",
        "ModificationRequestStatus",
        "Position",
        "Positions",
    }
)


def test_trading_all_matches_expected() -> None:
    mod = importlib.import_module("smartbroker_plus_api.trading")
    assert frozenset(mod.__all__) == EXPECTED_SYMBOLS


@pytest.mark.parametrize("symbol", sorted(EXPECTED_SYMBOLS))
def test_symbol_importable_from_trading(symbol: str) -> None:
    mod = importlib.import_module("smartbroker_plus_api.trading")
    assert hasattr(mod, symbol)


def test_non_advertised_symbol_not_importable_from_trading() -> None:
    mod = importlib.import_module("smartbroker_plus_api.trading")
    # Marketstate exists in the package but must not leak into the trading sub-namespace.
    assert not hasattr(mod, "Marketstate")


def test_order_state_scope_re_exported_in_trading_namespace() -> None:
    from smartbroker_plus_api import trading

    assert trading.OrderStateScope is not None
    assert "OrderStateScope" in trading.__all__

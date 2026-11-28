"""Public-surface assertions for the smartbroker_plus_sdk.market sub-namespace."""

import importlib

import pytest

EXPECTED_SYMBOLS = frozenset(
    {
        "Marketstate",
        "QuoteData",
        "CloseData",
        "Tradeability",
        "AssetDetails",
        "Exchange",
        "RiskHint",
        "TradeableExchanges",
        "TURBOCERTIFICATE_NOT_ALLOWED",
        "AssetQuotation",
        "InstrumentType",
        "ApiVersion",
    }
)


def test_market_all_matches_expected() -> None:
    mod = importlib.import_module("smartbroker_plus_sdk.market")
    assert frozenset(mod.__all__) == EXPECTED_SYMBOLS


@pytest.mark.parametrize("symbol", sorted(EXPECTED_SYMBOLS))
def test_symbol_importable_from_market(symbol: str) -> None:
    mod = importlib.import_module("smartbroker_plus_sdk.market")
    assert hasattr(mod, symbol)


def test_non_advertised_symbol_not_importable_from_market() -> None:
    mod = importlib.import_module("smartbroker_plus_sdk.market")
    # Order exists in the package but must not leak into the market sub-namespace.
    assert not hasattr(mod, "Order")

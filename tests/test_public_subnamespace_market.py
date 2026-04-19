"""Public-surface assertions for the smartbroker_plus_api.market sub-namespace."""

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
        "AssetQuotation",
        "InstrumentType",
    }
)


def test_market_all_matches_expected() -> None:
    mod = importlib.import_module("smartbroker_plus_api.market")
    assert frozenset(mod.__all__) == EXPECTED_SYMBOLS


@pytest.mark.parametrize("symbol", sorted(EXPECTED_SYMBOLS))
def test_symbol_importable_from_market(symbol: str) -> None:
    mod = importlib.import_module("smartbroker_plus_api.market")
    assert hasattr(mod, symbol)


def test_non_advertised_symbol_not_importable_from_market() -> None:
    with pytest.raises(ImportError):
        importlib.import_module("smartbroker_plus_api.market._NonExistent")

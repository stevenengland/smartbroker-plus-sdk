"""Public-surface assertions for the smartbroker_plus_api.account sub-namespace."""

import importlib

import pytest

EXPECTED_SYMBOLS = frozenset(
    {
        "PortfolioType",
        "RestAccount",
        "SecurityAccount",
        "CryptoAccount",
        "Portfolio",
        "CustomerProfileAccountNumbers",
        "CostReport",
        "CostReportOrderData",
        "CostReportPosition",
        "CostReportPositionType",
        "AccountTransactionListFilters",
        "AccountTransactions",
        "RestAccountTransaction",
        "TransactionType",
        "SortDirection",
    }
)


def test_account_all_matches_expected() -> None:
    mod = importlib.import_module("smartbroker_plus_api.account")
    assert frozenset(mod.__all__) == EXPECTED_SYMBOLS


@pytest.mark.parametrize("symbol", sorted(EXPECTED_SYMBOLS))
def test_symbol_importable_from_account(symbol: str) -> None:
    mod = importlib.import_module("smartbroker_plus_api.account")
    assert hasattr(mod, symbol)


def test_non_advertised_symbol_not_importable_from_account() -> None:
    with pytest.raises(ImportError):
        importlib.import_module("smartbroker_plus_api.account._NonExistent")

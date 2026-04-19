"""Tests for portfolio models deserialization."""

import pytest
from pydantic import ValidationError

from smartbroker_plus_api._models._portfolios import (
    CryptoAccount,
    Portfolio,
    PortfolioType,
    RestAccount,
    SecurityAccount,
)


def _rest_account_json() -> dict[str, object]:
    return {
        "accountId": "ACC-001",
        "iban": "DE89370400440532013000",
        "accountCurrency": "EUR",
        "buyingPower": 10000.5,
        "balance": 8500.25,
        "accountName": "Main Account",
    }


def _security_account_json() -> dict[str, object]:
    return {
        "accountNumber": "SEC-001",
        "accountCurrency": "EUR",
        "marketValue": 25000,
        "costValue": 20000,
        "absChange": 5000,
        "relChange": 25,
        "absChangeDay": 150,
        "relChangeDay": 0.6,
    }


def _crypto_account_json() -> dict[str, object]:
    return {
        "accountNumber": "CRY-001",
        "accountCurrency": "EUR",
        "marketValue": 3000,
        "costValue": 2500,
        "absChange": 500,
        "relChange": 20,
        "absChangeDay": -50,
        "relChangeDay": -1.64,
    }


def _portfolio_json() -> dict[str, object]:
    return {
        "id": "P-12345",
        "firstName": "Max",
        "lastName": "Mustermann",
        "portfolioName": "Hauptdepot",
        "currency": "EUR",
        "value": 38000.5,
        "totalBuyingPower": 10000.5,
        "absChange": 5500,
        "relChange": 16.93,
        "absChangeDay": 100,
        "relChangeDay": 0.26,
        "portfolioType": "TRADING",
        "tradingAllowed": True,
        "accounts": [_rest_account_json()],
        "cryptoAccounts": [_crypto_account_json()],
        "securityAccounts": [_security_account_json()],
    }


class TestPortfolioType:
    """PortfolioType enum matches vendor API values."""

    def test_trading_value(self) -> None:
        assert PortfolioType.TRADING == "TRADING"

    def test_interest_value(self) -> None:
        assert PortfolioType.INTEREST == "INTEREST"

    def test_rejects_unknown_value(self) -> None:
        with pytest.raises(ValueError):
            PortfolioType("UNKNOWN")


class TestRestAccount:
    """RestAccount deserializes vendor JSON with camelCase aliases."""

    def test_deserializes_full_response(self) -> None:
        account = RestAccount.model_validate(_rest_account_json())
        assert account.account_id == "ACC-001"
        assert account.iban == "DE89370400440532013000"
        assert account.account_currency == "EUR"
        assert account.buying_power == pytest.approx(10000.5)
        assert account.balance == pytest.approx(8500.25)
        assert account.account_name == "Main Account"

    def test_optional_fields_default_to_none(self) -> None:
        account = RestAccount.model_validate({})
        assert account.account_id is None
        assert account.iban is None
        assert account.buying_power is None

    def test_round_trip_serialization(self) -> None:
        account = RestAccount.model_validate(_rest_account_json())
        raw = account.model_dump(by_alias=True, exclude_none=True)
        restored = RestAccount.model_validate(raw)
        assert restored == account


class TestSecurityAccount:
    """SecurityAccount deserializes vendor JSON with camelCase aliases."""

    def test_deserializes_full_response(self) -> None:
        account = SecurityAccount.model_validate(_security_account_json())
        assert account.account_number == "SEC-001"
        assert account.account_currency == "EUR"
        assert account.market_value == pytest.approx(25000)
        assert account.cost_value == pytest.approx(20000)
        assert account.abs_change == pytest.approx(5000)
        assert account.rel_change == pytest.approx(25)
        assert account.abs_change_day == pytest.approx(150)
        assert account.rel_change_day == pytest.approx(0.6)

    def test_optional_fields_default_to_none(self) -> None:
        account = SecurityAccount.model_validate({})
        assert account.account_number is None
        assert account.market_value is None


class TestCryptoAccount:
    """CryptoAccount deserializes vendor JSON with camelCase aliases."""

    def test_deserializes_full_response(self) -> None:
        account = CryptoAccount.model_validate(_crypto_account_json())
        assert account.account_number == "CRY-001"
        assert account.market_value == pytest.approx(3000)
        assert account.abs_change_day == pytest.approx(-50)

    def test_optional_fields_default_to_none(self) -> None:
        account = CryptoAccount.model_validate({})
        assert account.account_number is None


class TestPortfolio:
    """Portfolio model deserializes the full vendor response."""

    def test_deserializes_full_response(self) -> None:
        portfolio = Portfolio.model_validate(_portfolio_json())
        assert portfolio.id == "P-12345"
        assert portfolio.first_name == "Max"
        assert portfolio.last_name == "Mustermann"
        assert portfolio.portfolio_name == "Hauptdepot"
        assert portfolio.currency == "EUR"
        assert portfolio.total_value == pytest.approx(38000.5)
        assert portfolio.total_buying_power == pytest.approx(10000.5)
        assert portfolio.portfolio_type == PortfolioType.TRADING
        assert portfolio.trading_allowed is True

    def test_contains_nested_accounts(self) -> None:
        portfolio = Portfolio.model_validate(_portfolio_json())
        assert len(portfolio.accounts) == 1
        assert isinstance(portfolio.accounts[0], RestAccount)
        assert len(portfolio.crypto_accounts) == 1
        assert isinstance(portfolio.crypto_accounts[0], CryptoAccount)
        assert len(portfolio.security_accounts) == 1
        assert isinstance(portfolio.security_accounts[0], SecurityAccount)

    def test_required_fields_enforced(self) -> None:
        with pytest.raises(ValidationError):
            Portfolio.model_validate({"value": 100})

    def test_minimal_required_fields(self) -> None:
        minimal = {
            "id": "P-1",
            "firstName": "A",
            "lastName": "B",
            "portfolioName": "Main",
            "currency": "EUR",
            "portfolioType": "TRADING",
            "tradingAllowed": True,
        }
        portfolio = Portfolio.model_validate(minimal)
        assert portfolio.id == "P-1"
        assert portfolio.accounts == []
        assert portfolio.crypto_accounts == []
        assert portfolio.security_accounts == []

    def test_interest_portfolio_type(self) -> None:
        raw = _portfolio_json()
        raw["portfolioType"] = "INTEREST"
        raw["portfolioName"] = "Zinskonto"
        portfolio = Portfolio.model_validate(raw)
        assert portfolio.portfolio_type == PortfolioType.INTEREST
        assert portfolio.portfolio_name == "Zinskonto"

    def test_round_trip_serialization(self) -> None:
        portfolio = Portfolio.model_validate(_portfolio_json())
        raw = portfolio.model_dump(by_alias=True, exclude_none=True)
        restored = Portfolio.model_validate(raw)
        assert restored == portfolio

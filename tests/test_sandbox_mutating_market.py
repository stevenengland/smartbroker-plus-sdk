"""Unit tests for the MARKET-vertical crypto-account skip path.

When the sandbox portfolio has no provisioned crypto account, the crypto
descriptor cannot resolve an ``accountNumber`` and the vertical must
``pytest.skip`` with a documented prerequisite rather than raising a
``ValueError`` from descriptor construction.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from mockito import unstub

from smartbroker_plus_sdk import SmartbrokerClient
from tests.sandbox.mutating._assets import (  # private-import-allow: test-suite-internal helper
    BITCOIN_CRYPTO,
    MERCEDES_BENZ_GETTEX,
)
from tests.sandbox.mutating._descriptors import (  # private-import-allow: test-suite-internal helper
    MarketDescriptor,
)
from tests.sandbox.mutating.test_market import _resolve_account_lookup_or_skip


def _fake_client_with_portfolios(portfolios: list[object]) -> SmartbrokerClient:
    client = SimpleNamespace(
        portfolios=SimpleNamespace(get_portfolios=lambda: portfolios),
    )
    return client  # type: ignore[return-value]


def _crypto_descriptor() -> MarketDescriptor:
    return MarketDescriptor(
        name="market_buy_crypto",
        direction="BUY",
        units=0.001,
        asset=BITCOIN_CRYPTO,
    )


def _equity_descriptor() -> MarketDescriptor:
    return MarketDescriptor(
        name="market_buy_equity",
        direction="BUY",
        units=1.0,
        asset=MERCEDES_BENZ_GETTEX,
    )


def test_skip_when_no_crypto_account_provisioned() -> None:
    try:
        portfolio = SimpleNamespace(crypto_accounts=[])
        client = _fake_client_with_portfolios([portfolio])
        with pytest.raises(pytest.skip.Exception, match="crypto"):
            _resolve_account_lookup_or_skip(client, _crypto_descriptor())
    finally:
        unstub()


def test_skip_when_crypto_account_has_no_account_number() -> None:
    try:
        account = SimpleNamespace(account_number=None)
        portfolio = SimpleNamespace(crypto_accounts=[account])
        client = _fake_client_with_portfolios([portfolio])
        with pytest.raises(pytest.skip.Exception, match="crypto"):
            _resolve_account_lookup_or_skip(client, _crypto_descriptor())
    finally:
        unstub()


def test_returns_lookup_when_crypto_account_present() -> None:
    try:
        account = SimpleNamespace(account_number="CR-123")
        portfolio = SimpleNamespace(crypto_accounts=[account])
        client = _fake_client_with_portfolios([portfolio])
        lookup = _resolve_account_lookup_or_skip(client, _crypto_descriptor())
        assert lookup("CRYPTO") == "CR-123"
    finally:
        unstub()


def test_equity_descriptor_never_skips() -> None:
    try:
        portfolio = SimpleNamespace(crypto_accounts=[])
        client = _fake_client_with_portfolios([portfolio])
        lookup = _resolve_account_lookup_or_skip(client, _equity_descriptor())
        assert lookup("EQUITY") is None
    finally:
        unstub()

"""Readonly sandbox: tradeability check."""

from __future__ import annotations

import os

import pytest

from smartbroker_plus_sdk import SmartbrokerClient, Tradeability


def test_tradeability_check(
    sandbox_client: SmartbrokerClient, sandbox_portfolio_id: str
) -> None:
    isin = os.environ.get("SB_SANDBOX_ISIN", "")
    if not isin:
        pytest.skip("SB_SANDBOX_ISIN not set")

    result = sandbox_client.tradeability.check_tradeability(sandbox_portfolio_id, isin)

    assert isinstance(result, Tradeability)
    assert result.tradeable is not None

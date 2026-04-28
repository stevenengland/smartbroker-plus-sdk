"""Readonly sandbox: marketstate crypto prices."""

from __future__ import annotations

import os

import pytest

from smartbroker_plus_sdk import Marketstate, SmartbrokerClient


def test_marketstate_get_crypto_prices(sandbox_client: SmartbrokerClient) -> None:
    isin = os.environ.get("SB_SANDBOX_CRYPTO_ISIN", "")
    if not isin:
        pytest.skip("SB_SANDBOX_CRYPTO_ISIN not set")

    result = sandbox_client.marketstate.get_crypto_prices(isin)

    assert isinstance(result, Marketstate)
    assert result.isin == isin

"""Readonly sandbox: marketstate crypto prices.

The endpoint serves the Baader crypto feed and nothing else. Both cases
here are live: the positive one proves the vendor's own sample crypto
instrument answers with a parsed model, the negative one proves a
securities ISIN does not. Neither is gated on an environment variable —
an unset variable substitutes nothing and silences nothing.
"""

from __future__ import annotations

import logging
import os

import pytest

from smartbroker_plus_sdk import Marketstate, SmartbrokerClient
from smartbroker_plus_sdk.exceptions import RetryExhaustedError, ServerError

# Bitcoin. The ISIN the vendor's own bruno sample "Get Crypto Prices"
# queries, and the one instrument observed answering 200 (production
# probe, 2026-08-05; see docs/api_official/documentation_issues.md).
VENDOR_SAMPLE_CRYPTO_ISIN = "XC000A2YY6Q6"

# Mercedes-Benz ordinary shares. A securities ISIN, observed answering
# 500 with a raw Spring error body rather than an RFC 9457 ProblemDetail
# (same probe, and reproduced against the sandbox on 2026-08-13).
SECURITIES_ISIN = "DE0007100000"

# Substitutes a different crypto instrument as the subject. It may
# widen coverage; it may never decide whether the test runs.
CRYPTO_ISIN_OVERRIDE_VAR = "SB_SANDBOX_CRYPTO_ISIN"


def resolve_crypto_subject() -> str:
    """Resolve the crypto instrument the positive case queries.

    Returns:
        The override ISIN when the environment supplies a non-empty one,
        otherwise the vendor's published sample crypto instrument.
    """
    return os.environ.get(CRYPTO_ISIN_OVERRIDE_VAR) or VENDOR_SAMPLE_CRYPTO_ISIN


def test_marketstate_get_crypto_prices(sandbox_client: SmartbrokerClient) -> None:
    isin = resolve_crypto_subject()

    result = sandbox_client.marketstate.get_crypto_prices(isin)

    assert isinstance(result, Marketstate)
    assert result.isin == isin


def test_marketstate_rejects_a_securities_isin(
    sandbox_client: SmartbrokerClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.WARNING):
        with pytest.raises(RetryExhaustedError) as exc_info:
            sandbox_client.marketstate.get_crypto_prices(SECURITIES_ISIN)

    assert isinstance(exc_info.value.__cause__, ServerError)
    assert any("retry exhausted" in record.message for record in caplog.records)

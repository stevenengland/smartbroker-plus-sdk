"""Unit coverage for the readonly marketstate test's subject resolution.

The live tier asserts against the vendor's own published sample crypto
instrument by default. The environment variable may only substitute a
different subject; it can never remove one, because an unset variable
used to reduce the endpoint's only live assertion to a skip.
"""

from __future__ import annotations

import pytest

from tests.sandbox.readonly.test_marketstate_get import (  # private-import-allow: test-suite-internal helper
    CRYPTO_ISIN_OVERRIDE_VAR,
    VENDOR_SAMPLE_CRYPTO_ISIN,
    resolve_crypto_subject,
)

_OVERRIDE_ISIN = "XC0000000001"


def test_subject_defaults_to_the_vendor_sample(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(CRYPTO_ISIN_OVERRIDE_VAR, raising=False)

    assert resolve_crypto_subject() == VENDOR_SAMPLE_CRYPTO_ISIN


def test_override_substitutes_the_subject(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(CRYPTO_ISIN_OVERRIDE_VAR, _OVERRIDE_ISIN)

    assert resolve_crypto_subject() == _OVERRIDE_ISIN


def test_empty_override_keeps_the_vendor_sample(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(CRYPTO_ISIN_OVERRIDE_VAR, "")

    assert resolve_crypto_subject() == VENDOR_SAMPLE_CRYPTO_ISIN

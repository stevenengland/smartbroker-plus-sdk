"""Network-free guards for the captured V2 account-transactions response.

The V2 transaction list has no SDK model yet — it lands with the surface
itself. What the committed fixture must already guarantee is everything a
downstream slice reads it for: that it is redacted, that ``totalRows``
counts the whole result set rather than the returned page, and that the
nested blocks the future model binds to are present as observed.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

_FIXTURE_PATH = (
    Path(__file__).resolve().parents[2]
    / "docs"
    / "api_official"
    / "captured_responses"
    / "account_transactions_v2"
    / "executed"
    / "GET_transactions.json"
)

# An IBAN as the vendor spells it: two country letters, two check digits,
# then at least ten alphanumerics. Deliberately loose — the point is to
# catch an unredacted one, not to validate a real account.
_IBAN_SHAPED = re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{10,}\b")


def _load() -> dict[str, Any]:
    return json.loads(_FIXTURE_PATH.read_text(encoding="utf-8"))


def _transactions() -> list[dict[str, Any]]:
    return _load()["accountTransactionList"]


def _scalars(payload: Any) -> list[Any]:
    if isinstance(payload, dict):
        return [leaf for value in payload.values() for leaf in _scalars(value)]
    if isinstance(payload, list):
        return [leaf for item in payload for leaf in _scalars(item)]
    return [payload]


class TestCapturedTransactionsAreRedacted:
    def test_no_iban_survives_in_any_string(self) -> None:
        strings = [leaf for leaf in _scalars(_load()) if isinstance(leaf, str)]

        offenders = [text for text in strings if _IBAN_SHAPED.search(text)]

        assert offenders == []

    def test_account_and_counterparty_identifiers_are_placeholders(self) -> None:
        blocks = [
            transaction.get(key, {})
            for transaction in _transactions()
            for key in ("accountDetails", "accountDetailsCounterParty")
        ]

        identifiers = [
            value
            for block in blocks
            for field, value in block.items()
            if field in {"accountNumber", "iban", "customerName"}
        ]

        assert identifiers
        assert all(value.startswith("<") for value in identifiers)


class TestCapturedTransactionsRecordTheirPagingContract:
    """``totalRows`` is the full result-set count, not the page's length.

    The exhaustion loop that old#630 builds terminates on this number, so a
    page-scoped value would silently stop it after one page. The fixture
    was captured with an explicit five-row page against an account holding
    far more, which is what makes the distinction observable at all.
    """

    def test_total_rows_exceeds_the_captured_page(self) -> None:
        payload = _load()

        assert payload["totalRows"] > len(payload["accountTransactionList"])

    def test_every_transaction_carries_the_nested_blocks_the_model_binds_to(
        self,
    ) -> None:
        for transaction in _transactions():
            assert "accountDetails" in transaction
            assert "accountDetailsCounterParty" in transaction
            assert "internalTransactionId" in transaction
            assert "transactionType" in transaction
            assert "transactionState" in transaction

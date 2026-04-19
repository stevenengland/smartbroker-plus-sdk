"""Tests for account transaction models deserialization."""

import pytest
from pydantic import ValidationError

from smartbroker_plus_api._models._account_transactions import (
    AccountTransactions,
    RestAccountTransaction,
)
from smartbroker_plus_api._models._common import TransactionType


def _full_transaction_json() -> dict[str, object]:
    return {
        "transactionId": "TX-001",
        "accountNumber": "ACC-123",
        "valueDate": "2024-01-15",
        "bookingDate": "2024-01-16",
        "transactionType": "BUY",
        "currencyShortCode": "EUR",
        "amount": "1500.00",
        "comment1": "Purchase NVDA",
        "comment2": "Ref: order-42",
        "bookingText": "Securities purchase",
        "counterPartyAccountNumber": "DE89370400440532013000",
        "counterPartyName": "Smartbroker AG",
        "referenceId": 9876543210,
    }


def _minimal_transaction_json() -> dict[str, object]:
    return {}


def _account_transactions_json(
    transactions: list[dict[str, object]] | None = None,
    total_rows: int | None = None,
) -> dict[str, object]:
    raw: dict[str, object] = {
        "accountTransactionList": [] if transactions is None else transactions,
    }
    if total_rows is not None:
        raw["totalRows"] = total_rows
    return raw


class TestRestAccountTransaction:
    """RestAccountTransaction deserializes vendor JSON and treats all fields optional."""

    def test_deserializes_full_response(self) -> None:
        tx = RestAccountTransaction.model_validate(_full_transaction_json())
        assert tx.transaction_id == "TX-001"
        assert tx.account_number == "ACC-123"
        assert tx.value_date == "2024-01-15"
        assert tx.booking_date == "2024-01-16"
        assert tx.transaction_type == TransactionType.BUY
        assert tx.currency_short_code == "EUR"
        assert tx.amount == "1500.00"
        assert tx.comment1 == "Purchase NVDA"
        assert tx.comment2 == "Ref: order-42"
        assert tx.booking_text == "Securities purchase"
        assert tx.counter_party_account_number == "DE89370400440532013000"
        assert tx.counter_party_name == "Smartbroker AG"
        assert tx.reference_id == 9876543210

    def test_all_fields_optional(self) -> None:
        tx = RestAccountTransaction.model_validate(_minimal_transaction_json())
        assert tx.transaction_id is None
        assert tx.account_number is None
        assert tx.value_date is None
        assert tx.booking_date is None
        assert tx.transaction_type is None
        assert tx.currency_short_code is None
        assert tx.amount is None
        assert tx.comment1 is None
        assert tx.comment2 is None
        assert tx.booking_text is None
        assert tx.counter_party_account_number is None
        assert tx.counter_party_name is None
        assert tx.reference_id is None

    def test_accepts_camelcase_aliases(self) -> None:
        tx = RestAccountTransaction.model_validate(_full_transaction_json())
        assert tx.transaction_id == "TX-001"
        assert tx.counter_party_name == "Smartbroker AG"

    def test_accepts_snake_case_names(self) -> None:
        raw = {
            "transaction_id": "TX-002",
            "account_number": "ACC-456",
            "transaction_type": "SELL",
        }
        tx = RestAccountTransaction.model_validate(raw)
        assert tx.transaction_id == "TX-002"
        assert tx.account_number == "ACC-456"
        assert tx.transaction_type == TransactionType.SELL

    @pytest.mark.parametrize(
        ("raw_type", "expected"),
        [
            ("UNDEFINED", TransactionType.UNDEFINED),
            ("ALL", TransactionType.ALL),
            ("BUY", TransactionType.BUY),
            ("SELL", TransactionType.SELL),
            ("BUY_CUSTOMERBONUS", TransactionType.BUY_CUSTOMERBONUS),
            ("SEPADEBITADVICE_INSTANT", TransactionType.SEPADEBITADVICE_INSTANT),
            ("SEPACREDITENTRY_INSTANT", TransactionType.SEPACREDITENTRY_INSTANT),
        ],
    )
    def test_known_transaction_type_variants(
        self, raw_type: str, expected: TransactionType
    ) -> None:
        raw = {"transactionType": raw_type}
        assert RestAccountTransaction.model_validate(raw).transaction_type == expected

    def test_rejects_unknown_transaction_type(self) -> None:
        raw = _full_transaction_json()
        raw["transactionType"] = "NOT_A_REAL_TYPE"
        with pytest.raises(ValidationError):
            RestAccountTransaction.model_validate(raw)


class TestAccountTransactions:
    """AccountTransactions wraps a list of RestAccountTransaction items."""

    def test_deserializes_full_response(self) -> None:
        raw = _account_transactions_json(
            transactions=[_full_transaction_json()],
            total_rows=1,
        )
        result = AccountTransactions.model_validate(raw)
        assert len(result.account_transaction_list) == 1
        assert isinstance(result.account_transaction_list[0], RestAccountTransaction)
        assert result.account_transaction_list[0].transaction_id == "TX-001"
        assert result.total_rows == 1

    def test_empty_transaction_list(self) -> None:
        raw = _account_transactions_json(transactions=[], total_rows=0)
        result = AccountTransactions.model_validate(raw)
        assert result.account_transaction_list == []
        assert result.total_rows == 0

    def test_total_rows_optional(self) -> None:
        raw = _account_transactions_json(transactions=[])
        result = AccountTransactions.model_validate(raw)
        assert result.total_rows is None

    def test_accepts_camelcase_alias(self) -> None:
        raw = {
            "accountTransactionList": [_full_transaction_json()],
            "totalRows": 42,
        }
        result = AccountTransactions.model_validate(raw)
        assert len(result.account_transaction_list) == 1
        assert result.total_rows == 42

    def test_accepts_snake_case_field_names(self) -> None:
        raw = {
            "account_transaction_list": [_full_transaction_json()],
            "total_rows": 5,
        }
        result = AccountTransactions.model_validate(raw)
        assert len(result.account_transaction_list) == 1
        assert result.total_rows == 5

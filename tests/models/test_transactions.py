"""Tests for transaction-service models."""

import pytest

from smartbroker_plus_api._models._transactions import (
    Transaction,
    TransactionDetail,
    TransactionDetailType,
    TransactionMode,
    TransactionStatus,
    TransactionStatusValue,
)


def _transaction_json() -> dict[str, object]:
    return {
        "id": "txn-uuid-001",
        "profileId": "prof-uuid-001",
        "correlationId": "corr-uuid-001",
        "title": "Order confirmation",
        "calculatedTan": "123456",
        "details": [
            {"key": "amount", "value": "100.00", "type": "CURRENCY"},
            {"key": "date", "value": "2024-01-01T00:00:00Z", "type": "DATE_TIME"},
        ],
        "status": "PENDING",
        "mode": "SIGNATURE",
        "createdAt": "2024-01-01T12:00:00Z",
    }


class TestTransactionStatusValue:
    @pytest.mark.parametrize(
        "value",
        ["PENDING", "APPROVED", "DENIED", "TIMED_OUT"],
    )
    def test_valid_enum_values(self, value: str) -> None:
        assert TransactionStatusValue(value).value == value

    def test_invalid_raises(self) -> None:
        with pytest.raises(ValueError):
            TransactionStatusValue("UNKNOWN")


class TestTransactionMode:
    @pytest.mark.parametrize(
        "value",
        ["SIGNATURE", "VERIFICATION_CODE", "ALL"],
    )
    def test_valid_enum_values(self, value: str) -> None:
        assert TransactionMode(value).value == value


class TestTransactionDetailType:
    @pytest.mark.parametrize(
        "value",
        ["DATE_TIME", "TEXT", "CURRENCY", "TITLE"],
    )
    def test_valid_enum_values(self, value: str) -> None:
        assert TransactionDetailType(value).value == value


class TestTransactionDetail:
    def test_deserializes_from_json(self) -> None:
        detail = TransactionDetail.model_validate(
            {"key": "amount", "value": "50.00", "type": "CURRENCY"}
        )
        assert detail.key == "amount"
        assert detail.value == "50.00"
        assert detail.type == TransactionDetailType.CURRENCY

    def test_all_fields_optional(self) -> None:
        detail = TransactionDetail.model_validate({})
        assert detail.key is None
        assert detail.value is None
        assert detail.type is None


class TestTransaction:
    def test_deserializes_full_json(self) -> None:
        txn = Transaction.model_validate(_transaction_json())
        assert txn.id == "txn-uuid-001"
        assert txn.profile_id == "prof-uuid-001"
        assert txn.correlation_id == "corr-uuid-001"
        assert txn.title == "Order confirmation"
        assert txn.calculated_tan == "123456"
        assert len(txn.details) == 2
        assert txn.status == TransactionStatusValue.PENDING
        assert txn.mode == TransactionMode.SIGNATURE

    def test_correlation_id_is_optional(self) -> None:
        data = {k: v for k, v in _transaction_json().items() if k != "correlationId"}
        txn = Transaction.model_validate(data)
        assert txn.correlation_id is None


class TestTransactionStatus:
    @pytest.mark.parametrize(
        "status_value",
        ["PENDING", "APPROVED", "DENIED", "TIMED_OUT"],
    )
    def test_deserializes_status(self, status_value: str) -> None:
        ts = TransactionStatus.model_validate({"status": status_value})
        assert ts.status == TransactionStatusValue(status_value)

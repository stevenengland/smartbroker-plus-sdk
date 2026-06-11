"""Pure-helper tests for the Transactions request builders.

No httpx, no mockito — just assertions over the descriptor returned by
``build_*_request`` functions.
"""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

import dataclasses

import pytest

from smartbroker_plus_sdk._models._transactions import Transaction, TransactionStatus
from smartbroker_plus_sdk._resources._transactions_requests import (
    build_get_status_request,
    build_list_pending_request,
    pending_transactions_path,
    prepare_get_status,
    prepare_list_pending,
    transaction_status_path,
)
from smartbroker_plus_sdk._resources._request import ResourceRequest

_TXN_ID = "abc12345-0000-0000-0000-000000000000"
_PENDING_PATH = "/transaction-service/api/v1/transactions/me"
_STATUS_PATH = f"{_PENDING_PATH}/{_TXN_ID}/status"

_INVALID_ID_CASES = (
    ("", "transaction_id.*invalid characters"),
    ("../../../etc/passwd", "transaction_id.*invalid characters"),
    ("abc/def", "transaction_id.*invalid characters"),
    ("abc def", "transaction_id.*invalid characters"),
    ("abc\x00def", "transaction_id.*invalid characters"),
    ("abc\ndef", "transaction_id.*invalid characters"),
)
_INVALID_ID_IDS = (
    "empty",
    "traversal",
    "slash",
    "space",
    "null",
    "newline",
)


class TestPendingTransactionsPath:
    """``pending_transactions_path`` returns the fixed endpoint path."""

    def test_returns_expected_path(self) -> None:
        assert pending_transactions_path() == _PENDING_PATH


class TestTransactionStatusPath:
    """``transaction_status_path`` builds the path and rejects invalid IDs."""

    def test_builds_expected_path(self) -> None:
        assert transaction_status_path(_TXN_ID) == _STATUS_PATH

    @pytest.mark.parametrize(
        ("transaction_id", "match_pattern"),
        _INVALID_ID_CASES,
        ids=_INVALID_ID_IDS,
    )
    def test_rejects_invalid_transaction_id(
        self, transaction_id: str, match_pattern: str
    ) -> None:
        with pytest.raises(ValueError, match=match_pattern):
            transaction_status_path(transaction_id)


class TestBuildListPendingRequest:
    """``build_list_pending_request`` describes ``GET /transaction-service/api/v1/transactions/me``."""

    def test_builds_expected_descriptor(self) -> None:
        assert build_list_pending_request() == ResourceRequest(
            method="GET", path=_PENDING_PATH
        )

    def test_descriptor_is_frozen(self) -> None:
        req = build_list_pending_request()
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(req, "method", "POST")


class TestBuildGetStatusRequest:
    """``build_get_status_request`` describes ``GET /transaction-service/api/v1/transactions/me/{id}/status``."""

    def test_builds_expected_descriptor(self) -> None:
        assert build_get_status_request(_TXN_ID) == ResourceRequest(
            method="GET", path=_STATUS_PATH
        )

    def test_descriptor_is_frozen(self) -> None:
        req = build_get_status_request(_TXN_ID)
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(req, "method", "POST")

    @pytest.mark.parametrize(
        ("transaction_id", "match_pattern"),
        _INVALID_ID_CASES,
        ids=_INVALID_ID_IDS,
    )
    def test_rejects_invalid_transaction_id(
        self, transaction_id: str, match_pattern: str
    ) -> None:
        with pytest.raises(ValueError, match=match_pattern):
            build_get_status_request(transaction_id)


def test_prepare_list_pending_returns_request_and_model() -> None:
    # when
    req, model = prepare_list_pending()
    # then
    assert req == ResourceRequest(method="GET", path=_PENDING_PATH)
    assert model is Transaction


def test_prepare_get_status_returns_request_and_model() -> None:
    # when
    req, model = prepare_get_status(_TXN_ID)
    # then
    assert req == ResourceRequest(method="GET", path=_STATUS_PATH)
    assert model is TransactionStatus


def test_prepare_get_status_rejects_invalid_transaction_id() -> None:
    with pytest.raises(ValueError, match="transaction_id.*invalid characters"):
        prepare_get_status("abc/def")

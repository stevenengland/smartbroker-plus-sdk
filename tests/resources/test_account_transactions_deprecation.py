"""The V1 account-transactions read path is soft-deprecated: it warns, and works."""

import re
import warnings

import pytest

from smartbroker_plus_sdk import (
    AccountTransactions,
    AsyncSmartbrokerClient,
    SmartbrokerClient,
)
from tests._v1_deprecation import (
    V1_DEPRECATION_PATTERN,
)
from tests.resources._account_transactions_stubs import (
    async_stub,
    sync_stub,
)

_PORTFOLIO = "P-1"
_ACCOUNT = "ACC-42"
_V2_MIGRATION_TARGET = "get_account_transactions_v2"


def _account_transactions_json() -> dict[str, object]:
    return {
        "accountTransactionList": [{"transactionId": "TX-001", "amount": "500.00"}],
        "totalRows": 1,
    }


def _sync_client() -> SmartbrokerClient:
    return sync_stub(_account_transactions_json()).client


def _async_client() -> AsyncSmartbrokerClient:
    return async_stub(_account_transactions_json()).client


def _v1_warning_message() -> str:
    with pytest.warns(DeprecationWarning, match=V1_DEPRECATION_PATTERN) as recorded:
        _sync_client().account_transactions.get_account_transactions(
            _PORTFOLIO,
            _ACCOUNT,
        )
    return str(recorded[0].message)


class TestV1DeprecationWarning:
    """Reading through V1 surfaces the vendor's deprecation marker."""

    def test_sync_call_warns_and_names_the_replacement(self) -> None:
        client = _sync_client()

        with pytest.warns(DeprecationWarning, match=_V2_MIGRATION_TARGET):
            client.account_transactions.get_account_transactions(_PORTFOLIO, _ACCOUNT)

    @pytest.mark.asyncio
    async def test_async_call_warns_and_names_the_replacement(self) -> None:
        client = _async_client()

        with pytest.warns(DeprecationWarning, match=_V2_MIGRATION_TARGET):
            await client.account_transactions.get_account_transactions(
                _PORTFOLIO,
                _ACCOUNT,
            )

    def test_message_names_the_vendor_marker(self) -> None:
        assert "deprecated: true" in _v1_warning_message()

    def test_sync_warning_points_at_the_caller(self) -> None:
        client = _sync_client()

        with warnings.catch_warnings(record=True) as recorded:
            warnings.simplefilter("always", DeprecationWarning)
            client.account_transactions.get_account_transactions(_PORTFOLIO, _ACCOUNT)

        assert recorded[0].filename == __file__

    @pytest.mark.asyncio
    async def test_async_warning_points_at_the_caller(self) -> None:
        client = _async_client()

        with warnings.catch_warnings(record=True) as recorded:
            warnings.simplefilter("always", DeprecationWarning)
            await client.account_transactions.get_account_transactions(
                _PORTFOLIO,
                _ACCOUNT,
            )

        assert recorded[0].filename == __file__

    def test_message_announces_no_removal_release(self) -> None:
        message = _v1_warning_message()

        assert "remov" not in message.lower()
        assert re.search(r"\bversion\b|\brelease\b|\d+\.\d+", message) is None

    def test_v1_still_returns_its_own_model(self) -> None:
        client = _sync_client()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            result = client.account_transactions.get_account_transactions(
                _PORTFOLIO,
                _ACCOUNT,
            )

        assert isinstance(result, AccountTransactions)
        assert result.account_transaction_list[0].transaction_id == "TX-001"


def _sync_v2_client() -> SmartbrokerClient:
    return sync_stub(
        {
            "accountTransactionList": [{"internalTransactionId": "TX-001"}],
            "totalRows": 1,
        },
    ).client


class TestV2ReadPathDoesNotWarn:
    """The successor surface is not itself deprecated."""

    def test_get_account_transactions_v2_is_silent(self) -> None:
        client = _sync_v2_client()

        with warnings.catch_warnings():
            warnings.simplefilter("error", DeprecationWarning)
            client.account_transactions.get_account_transactions_v2(
                _PORTFOLIO,
                _ACCOUNT,
            )

    def test_iter_all_v2_is_silent(self) -> None:
        client = _sync_v2_client()

        with warnings.catch_warnings():
            warnings.simplefilter("error", DeprecationWarning)
            walked = client.account_transactions.iter_all_v2(_PORTFOLIO, _ACCOUNT)
            assert len(list(walked)) == 1

"""The V1 account-transactions read path is soft-deprecated: it warns, and works."""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

import re
import warnings

import pytest

from smartbroker_plus_sdk import AccountTransactions
from smartbroker_plus_sdk._resources._account_transactions import (
    AccountTransactions as AccountTransactionsResource,
)
from smartbroker_plus_sdk._resources._account_transactions_async import (
    AsyncAccountTransactions as AsyncAccountTransactionsResource,
)
from smartbroker_plus_sdk._resources._account_transactions_requests import (
    _V1_DEPRECATION,
)
from tests.resources._account_transactions_stubs import (  # private-import-allow: test-suite-internal helper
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


def _sync_resource() -> AccountTransactionsResource:
    return sync_stub(_account_transactions_json()).resource


def _async_resource() -> AsyncAccountTransactionsResource:
    return async_stub(_account_transactions_json()).resource


class TestV1DeprecationWarning:
    """Reading through V1 surfaces the vendor's deprecation marker."""

    def test_sync_call_warns_and_names_the_replacement(self) -> None:
        resource = _sync_resource()

        with pytest.warns(DeprecationWarning, match=_V2_MIGRATION_TARGET):
            resource.get_account_transactions(_PORTFOLIO, _ACCOUNT)

    @pytest.mark.asyncio
    async def test_async_call_warns_and_names_the_replacement(self) -> None:
        resource = _async_resource()

        with pytest.warns(DeprecationWarning, match=_V2_MIGRATION_TARGET):
            await resource.get_account_transactions(_PORTFOLIO, _ACCOUNT)

    def test_message_names_the_vendor_marker(self) -> None:
        assert "deprecated: true" in _V1_DEPRECATION

    def test_sync_warning_points_at_the_caller(self) -> None:
        resource = _sync_resource()

        with warnings.catch_warnings(record=True) as recorded:
            warnings.simplefilter("always", DeprecationWarning)
            resource.get_account_transactions(_PORTFOLIO, _ACCOUNT)

        assert recorded[0].filename == __file__

    @pytest.mark.asyncio
    async def test_async_warning_points_at_the_caller(self) -> None:
        resource = _async_resource()

        with warnings.catch_warnings(record=True) as recorded:
            warnings.simplefilter("always", DeprecationWarning)
            await resource.get_account_transactions(_PORTFOLIO, _ACCOUNT)

        assert recorded[0].filename == __file__

    def test_message_announces_no_removal_release(self) -> None:
        assert "remov" not in _V1_DEPRECATION.lower()
        assert re.search(r"\bversion\b|\brelease\b|\d+\.\d+", _V1_DEPRECATION) is None

    def test_v1_still_returns_its_own_model(self) -> None:
        resource = _sync_resource()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            result = resource.get_account_transactions(_PORTFOLIO, _ACCOUNT)

        assert isinstance(result, AccountTransactions)
        assert result.account_transaction_list[0].transaction_id == "TX-001"


def _account_transactions_v2_json() -> dict[str, object]:
    return {
        "accountTransactionList": [{"internalTransactionId": "TX-001"}],
        "totalRows": 1,
    }


def _sync_v2_resource() -> AccountTransactionsResource:
    return sync_stub(_account_transactions_v2_json()).resource


class TestV2ReadPathDoesNotWarn:
    """The successor surface is not itself deprecated."""

    def test_get_account_transactions_v2_is_silent(self) -> None:
        resource = _sync_v2_resource()

        with warnings.catch_warnings():
            warnings.simplefilter("error", DeprecationWarning)
            resource.get_account_transactions_v2(_PORTFOLIO, _ACCOUNT)

    def test_iter_all_v2_is_silent(self) -> None:
        resource = _sync_v2_resource()

        with warnings.catch_warnings():
            warnings.simplefilter("error", DeprecationWarning)
            assert len(list(resource.iter_all_v2(_PORTFOLIO, _ACCOUNT))) == 1

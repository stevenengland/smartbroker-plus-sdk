"""Pure-helper tests for the Account Transactions request builders.

No httpx, no mockito — just assertions over the descriptor returned by
``build_*_request`` functions.
"""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

import dataclasses

import pytest

from smartbroker_plus_sdk import SortDirection
from smartbroker_plus_sdk import Paging
from smartbroker_plus_sdk import AccountTransactionListFilters
from smartbroker_plus_sdk._models._account_transactions import (
    AccountTransactions as AccountTransactionsModel,
)
from smartbroker_plus_sdk._resources._account_transactions_requests import (
    account_transactions_path,
    build_get_account_transactions_request,
    prepare_get_account_transactions,
)
from smartbroker_plus_sdk._resources._request import ResourceRequest

_PORTFOLIO = "P-1"
_ACCOUNT = "ACC-42"
_EXPECTED_PATH = f"/b2b/api/v1/portfolios/{_PORTFOLIO}/accounttransactions/{_ACCOUNT}"

_INVALID_PATH_CASES = (
    ("", _ACCOUNT, "portfolio_id.*invalid characters"),
    ("P/1", _ACCOUNT, "portfolio_id.*invalid characters"),
    ("P 1", _ACCOUNT, "portfolio_id.*invalid characters"),
    ("../admin", _ACCOUNT, "portfolio_id.*invalid characters"),
    (_PORTFOLIO, "", "account_id.*invalid characters"),
    (_PORTFOLIO, "ACC/42", "account_id.*invalid characters"),
    (_PORTFOLIO, "ACC 42", "account_id.*invalid characters"),
    (_PORTFOLIO, "../evil", "account_id.*invalid characters"),
)
_INVALID_PATH_IDS = (
    "empty-portfolio",
    "slash-portfolio",
    "space-portfolio",
    "traversal-portfolio",
    "empty-account",
    "slash-account",
    "space-account",
    "traversal-account",
)


class TestAccountTransactionsPath:
    """``account_transactions_path`` builds the expected path and rejects invalid segments."""

    def test_builds_expected_path(self) -> None:
        assert (
            account_transactions_path(_PORTFOLIO, account_id=_ACCOUNT) == _EXPECTED_PATH
        )

    @pytest.mark.parametrize(
        ("portfolio_id", "account_id", "match_pattern"),
        _INVALID_PATH_CASES,
        ids=_INVALID_PATH_IDS,
    )
    def test_rejects_invalid_path_segments(
        self, portfolio_id: str, account_id: str, match_pattern: str
    ) -> None:
        with pytest.raises(ValueError, match=match_pattern):
            account_transactions_path(portfolio_id, account_id=account_id)


class TestBuildGetAccountTransactionsRequest:
    """``build_get_account_transactions_request`` describes the GET endpoint."""

    def test_builds_expected_descriptor_without_filters(self) -> None:
        assert build_get_account_transactions_request(
            _PORTFOLIO, account_id=_ACCOUNT
        ) == ResourceRequest(method="GET", path=_EXPECTED_PATH)

    def test_builds_descriptor_with_all_filters(self) -> None:
        filters = AccountTransactionListFilters(
            paging=Paging(page_offset=1, page_size=10),
            sort_direction=SortDirection.DESC,
            sort_columns=["bookingDate"],
        )
        req = build_get_account_transactions_request(
            _PORTFOLIO, account_id=_ACCOUNT, filters=filters
        )
        assert req == ResourceRequest(
            method="GET",
            path=_EXPECTED_PATH,
            query_params={
                "pageOffset": "1",
                "pageSize": "10",
                "sortDirection": "DESC",
                "sortColumns": ["bookingDate"],
            },
        )

    def test_paging_params_always_present(self) -> None:
        filters = AccountTransactionListFilters(paging=Paging(page_offset=5))
        req = build_get_account_transactions_request(
            _PORTFOLIO, account_id=_ACCOUNT, filters=filters
        )
        assert req.query_params is not None
        assert req.query_params["pageOffset"] == "5"
        assert "pageSize" in req.query_params

    def test_descriptor_is_frozen(self) -> None:
        req = build_get_account_transactions_request(_PORTFOLIO, account_id=_ACCOUNT)
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(req, "method", "POST")


class TestAccountTransactionListFilters:
    """``AccountTransactionListFilters`` composes ``Paging`` with 1-based defaults."""

    def test_default_filters_include_pageoffset_1(self) -> None:
        filters = AccountTransactionListFilters()
        req = build_get_account_transactions_request(
            _PORTFOLIO, account_id=_ACCOUNT, filters=filters
        )
        assert req.query_params is not None
        assert req.query_params.get("pageOffset") == "1"

    def test_page_offset_zero_raises(self) -> None:
        with pytest.raises(ValueError, match="page_offset"):
            AccountTransactionListFilters(paging=Paging(page_offset=0))


def test_prepare_get_account_transactions_returns_request_and_model() -> None:
    # when
    req, model = prepare_get_account_transactions(_PORTFOLIO, _ACCOUNT)
    # then
    assert req == ResourceRequest(method="GET", path=_EXPECTED_PATH)
    assert model is AccountTransactionsModel


def test_prepare_get_account_transactions_forwards_filters() -> None:
    filters = AccountTransactionListFilters(
        paging=Paging(page_offset=1, page_size=10),
        sort_direction=SortDirection.DESC,
        sort_columns=["bookingDate"],
    )
    # when
    req, model = prepare_get_account_transactions(_PORTFOLIO, _ACCOUNT, filters=filters)
    # then
    assert req.query_params == {
        "pageOffset": "1",
        "pageSize": "10",
        "sortDirection": "DESC",
        "sortColumns": ["bookingDate"],
    }
    assert model is AccountTransactionsModel


def test_prepare_get_account_transactions_rejects_invalid_segments() -> None:
    with pytest.raises(ValueError, match="portfolio_id.*invalid characters"):
        prepare_get_account_transactions("P/1", _ACCOUNT)

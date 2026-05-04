"""Pure-helper tests for the Account Transactions request builders.

No httpx, no mockito — just assertions over the descriptor returned by
``build_*_request`` functions.
"""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

import dataclasses

import pytest

from smartbroker_plus_sdk._models._common import SortDirection
from smartbroker_plus_sdk._resources._account_transactions_requests import (
    AccountTransactionListFilters,
    account_transactions_path,
    build_get_account_transactions_request,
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
            page_offset=0,
            page_size=10,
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
                "pageOffset": "0",
                "pageSize": "10",
                "sortDirection": "DESC",
                "sortColumns": ["bookingDate"],
            },
        )

    def test_omits_none_filter_fields(self) -> None:
        filters = AccountTransactionListFilters(page_offset=5)
        req = build_get_account_transactions_request(
            _PORTFOLIO, account_id=_ACCOUNT, filters=filters
        )
        assert req.query_params == {"pageOffset": "5"}

    def test_descriptor_is_frozen(self) -> None:
        req = build_get_account_transactions_request(_PORTFOLIO, account_id=_ACCOUNT)
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(req, "method", "POST")


class TestAccountTransactionListFilters:
    """``AccountTransactionListFilters`` validates pagination at construction."""

    @pytest.mark.parametrize(
        ("page_offset", "page_size", "match"),
        [
            (-1, None, "page_offset"),
            (None, 0, "page_size"),
        ],
    )
    def test_invalid_pagination_raises(
        self,
        page_offset: int | None,
        page_size: int | None,
        match: str,
    ) -> None:
        with pytest.raises(ValueError, match=match):
            AccountTransactionListFilters(page_offset=page_offset, page_size=page_size)

    def test_valid_pagination(self) -> None:
        f = AccountTransactionListFilters(page_offset=0, page_size=1)
        assert f.page_offset == 0
        assert f.page_size == 1

    def test_all_none_is_valid(self) -> None:
        f = AccountTransactionListFilters()
        assert f.page_offset is None
        assert f.page_size is None

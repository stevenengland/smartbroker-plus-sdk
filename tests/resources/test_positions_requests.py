"""Pure-helper tests for the Positions request builders.

No httpx, no mockito — just assertions over the descriptor returned by
``build_*_request`` functions.
"""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

import dataclasses

import pytest

from smartbroker_plus_sdk import Positions
from smartbroker_plus_sdk import SortDirection
from smartbroker_plus_sdk import Paging
from smartbroker_plus_sdk import PositionListFilters
from smartbroker_plus_sdk._resources._positions_requests import (
    build_list_positions_for_account_request,
    build_list_positions_request,
    check_iter_all_paging,
    iter_all_page_filters,
    positions_path,
    prepare_get_positions,
    prepare_get_positions_for_account,
)
from smartbroker_plus_sdk._resources._request import ResourceRequest

_PORTFOLIO = "P-1"
_ACCOUNT = "ACC-99"
_DEFAULT_PATH = f"/b2b/api/v1/portfolios/{_PORTFOLIO}/positions"
_ACCOUNT_PATH = f"/b2b/api/v1/portfolios/{_PORTFOLIO}/account/{_ACCOUNT}/positions"

_INVALID_PORTFOLIO_CASES = (
    ("", "portfolio_id.*invalid characters"),
    ("P/1", "portfolio_id.*invalid characters"),
    ("P 1", "portfolio_id.*invalid characters"),
    ("../admin", "portfolio_id.*invalid characters"),
    ("P-1/../../secret", "portfolio_id.*invalid characters"),
)
_INVALID_PORTFOLIO_IDS = ("empty", "slash", "space", "traversal", "deep-traversal")

_INVALID_ACCOUNT_CASES = (
    ("", "account_number.*invalid characters"),
    ("ACC/99", "account_number.*invalid characters"),
    ("ACC 99", "account_number.*invalid characters"),
    ("../evil", "account_number.*invalid characters"),
)
_INVALID_ACCOUNT_IDS = ("empty", "slash", "space", "traversal")


class TestPositionsPath:
    """``positions_path`` builds expected paths and rejects invalid segments."""

    def test_default_path(self) -> None:
        assert positions_path(_PORTFOLIO) == _DEFAULT_PATH

    def test_account_path(self) -> None:
        assert positions_path(_PORTFOLIO, _ACCOUNT) == _ACCOUNT_PATH

    @pytest.mark.parametrize(
        ("portfolio_id", "match_pattern"),
        _INVALID_PORTFOLIO_CASES,
        ids=_INVALID_PORTFOLIO_IDS,
    )
    def test_rejects_invalid_portfolio_id(
        self, portfolio_id: str, match_pattern: str
    ) -> None:
        with pytest.raises(ValueError, match=match_pattern):
            positions_path(portfolio_id)

    @pytest.mark.parametrize(
        ("account_number", "match_pattern"),
        _INVALID_ACCOUNT_CASES,
        ids=_INVALID_ACCOUNT_IDS,
    )
    def test_rejects_invalid_account_number(
        self, account_number: str, match_pattern: str
    ) -> None:
        with pytest.raises(ValueError, match=match_pattern):
            positions_path(_PORTFOLIO, account_number=account_number)


class TestBuildListPositionsRequest:
    """``build_list_positions_request`` describes the default-account GET endpoint."""

    def test_builds_descriptor_without_filters(self) -> None:
        assert build_list_positions_request(_PORTFOLIO) == ResourceRequest(
            method="GET", path=_DEFAULT_PATH
        )

    def test_builds_descriptor_with_all_filters(self) -> None:
        filters = PositionListFilters(
            paging=Paging(page_offset=2, page_size=20),
            sort_direction=SortDirection.DESC,
            sort_columns=["units"],
        )
        req = build_list_positions_request(_PORTFOLIO, filters)
        assert req == ResourceRequest(
            method="GET",
            path=_DEFAULT_PATH,
            query_params={
                "pageOffset": "2",
                "pageSize": "20",
                "sortDirection": "DESC",
                "sortColumns": ["units"],
            },
        )

    def test_paging_always_included_in_query(self) -> None:
        filters = PositionListFilters(paging=Paging(page_offset=5, page_size=10))
        req = build_list_positions_request(_PORTFOLIO, filters)
        assert req.query_params == {"pageOffset": "5", "pageSize": "10"}

    def test_descriptor_is_frozen(self) -> None:
        req = build_list_positions_request(_PORTFOLIO)
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(req, "method", "POST")


class TestBuildListPositionsForAccountRequest:
    """``build_list_positions_for_account_request`` describes the account-scoped GET endpoint."""

    def test_builds_descriptor_without_filters(self) -> None:
        assert build_list_positions_for_account_request(
            _PORTFOLIO, _ACCOUNT
        ) == ResourceRequest(method="GET", path=_ACCOUNT_PATH)

    def test_builds_descriptor_with_all_filters(self) -> None:
        filters = PositionListFilters(
            paging=Paging(page_offset=1, page_size=10),
            sort_direction=SortDirection.ASC,
        )
        req = build_list_positions_for_account_request(_PORTFOLIO, _ACCOUNT, filters)
        assert req == ResourceRequest(
            method="GET",
            path=_ACCOUNT_PATH,
            query_params={
                "pageOffset": "1",
                "pageSize": "10",
                "sortDirection": "ASC",
            },
        )

    def test_sort_only_filter_includes_default_paging(self) -> None:
        filters = PositionListFilters(sort_direction=SortDirection.DESC)
        req = build_list_positions_for_account_request(_PORTFOLIO, _ACCOUNT, filters)
        assert req.query_params == {
            "pageOffset": "1",
            "pageSize": "20",
            "sortDirection": "DESC",
        }

    def test_descriptor_is_frozen(self) -> None:
        req = build_list_positions_for_account_request(_PORTFOLIO, _ACCOUNT)
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(req, "path", "/other")


class TestPositionListFilters:
    """``PositionListFilters`` composes ``Paging`` and enforces 1-based offsets."""

    def test_default_paging_is_offset_one(self) -> None:
        f = PositionListFilters()
        assert f.paging.page_offset == 1
        assert f.paging.page_size == 20

    def test_offset_zero_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="page_offset"):
            PositionListFilters(paging=Paging(page_offset=0))

    def test_negative_offset_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="page_offset"):
            PositionListFilters(paging=Paging(page_offset=-1))

    def test_zero_size_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="page_size"):
            PositionListFilters(paging=Paging(page_size=0))


class TestDefaultPagingWireValue:
    """default PositionListFilters() sends pageOffset=1 on the wire."""

    def test_default_filters_produce_page_offset_one(self) -> None:
        req = build_list_positions_for_account_request(
            _PORTFOLIO, _ACCOUNT, PositionListFilters()
        )
        assert req.query_params is not None
        assert req.query_params.get("pageOffset") == "1"


# ---------------------------------------------------------------------------
# prepare_* helpers
# ---------------------------------------------------------------------------


class TestPrepareGetPositions:
    def test_returns_request_and_model(self) -> None:
        descriptor, model = prepare_get_positions(_PORTFOLIO)
        assert model is Positions
        assert descriptor == ResourceRequest(method="GET", path=_DEFAULT_PATH)

    def test_passes_filters_through_to_query_params(self) -> None:
        descriptor, _ = prepare_get_positions(_PORTFOLIO, filters=PositionListFilters())
        assert descriptor.query_params is not None
        assert descriptor.query_params.get("pageOffset") == "1"


class TestPrepareGetPositionsForAccount:
    def test_returns_request_and_model(self) -> None:
        descriptor, model = prepare_get_positions_for_account(_PORTFOLIO, _ACCOUNT)
        assert model is Positions
        assert descriptor == ResourceRequest(method="GET", path=_ACCOUNT_PATH)


# ---------------------------------------------------------------------------
# iter_all pagination helpers
# ---------------------------------------------------------------------------


class TestIterAllPaging:
    def test_rejects_caller_preset_paging(self) -> None:
        filters = PositionListFilters(paging=Paging(page_offset=3, page_size=50))
        with pytest.raises(ValueError, match="iter_all manages pagination"):
            check_iter_all_paging(filters)

    def test_accepts_default_paging(self) -> None:
        check_iter_all_paging(PositionListFilters())

    def test_page_filters_set_offset_and_size(self) -> None:
        page = iter_all_page_filters(
            PositionListFilters(), page_ordinal=2, page_size=100
        )
        assert page.paging == Paging(page_offset=101, page_size=100)

    def test_page_filters_preserve_other_fields(self) -> None:
        base = PositionListFilters(sort_direction=SortDirection.ASC)
        page = iter_all_page_filters(base, page_ordinal=1, page_size=20)
        assert page.sort_direction is SortDirection.ASC
        assert page.paging == Paging(page_offset=1, page_size=20)

    def test_page_offset_sequence_advances_by_the_page_size(self) -> None:
        base = PositionListFilters()
        offsets = [
            iter_all_page_filters(base, page_ordinal=n, page_size=25).paging.page_offset
            for n in range(1, 4)
        ]
        assert offsets == [1, 26, 51]

"""Pure-helper tests for the V2 Account Transactions request builders.

No httpx, no mockito — just assertions over the descriptor returned by
``build_*_request`` functions.
"""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

import dataclasses
from datetime import date

import pytest

from smartbroker_plus_sdk import (
    AccountTransactionV2ListFilters,
    Paging,
    SortDirection,
    TransactionDateMode,
    TransactionSortField,
)
from smartbroker_plus_sdk._models._account_transactions_v2 import (
    AccountTransactionsV2 as AccountTransactionsV2Model,
)
from smartbroker_plus_sdk._resources._account_transactions_requests import (
    AccountTransactionListFilters,
    account_transactions_v2_path,
    build_get_account_transactions_v2_request,
    check_iter_all_paging,
    iter_all_page_filters,
    prepare_get_account_transactions_v2,
)
from smartbroker_plus_sdk._resources._request import ResourceRequest

_PORTFOLIO = "P-1"
_ACCOUNT = "ACC-42"
_EXPECTED_PATH = f"/b2b/api/v2/portfolios/{_PORTFOLIO}/account/{_ACCOUNT}/transactions"

_INVALID_PATH_CASES = (
    ("", _ACCOUNT, "portfolio_id.*invalid characters"),
    ("P/1", _ACCOUNT, "portfolio_id.*invalid characters"),
    ("P 1", _ACCOUNT, "portfolio_id.*invalid characters"),
    ("../admin", _ACCOUNT, "portfolio_id.*invalid characters"),
    (_PORTFOLIO, "", "account_number.*invalid characters"),
    (_PORTFOLIO, "ACC/42", "account_number.*invalid characters"),
    (_PORTFOLIO, "ACC 42", "account_number.*invalid characters"),
    (_PORTFOLIO, "../evil", "account_number.*invalid characters"),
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


class TestAccountTransactionsV2Path:
    """The V2 path is account-number scoped and rejects unsafe segments."""

    def test_builds_expected_path(self) -> None:
        built = account_transactions_v2_path(_PORTFOLIO, account_number=_ACCOUNT)

        assert built == _EXPECTED_PATH

    def test_the_v1_path_is_left_alone(self) -> None:
        """Both live in the same module; the V2 one must not shadow V1's shape."""
        built = account_transactions_v2_path(_PORTFOLIO, account_number=_ACCOUNT)

        assert "accounttransactions" not in built
        assert built.startswith("/b2b/api/v2/")

    @pytest.mark.parametrize(
        ("portfolio_id", "account_number", "match_pattern"),
        _INVALID_PATH_CASES,
        ids=_INVALID_PATH_IDS,
    )
    def test_rejects_invalid_path_segments(
        self, portfolio_id: str, account_number: str, match_pattern: str
    ) -> None:
        with pytest.raises(ValueError, match=match_pattern):
            account_transactions_v2_path(portfolio_id, account_number=account_number)


class TestBuildGetAccountTransactionsV2Request:
    """The descriptor carries the Bruno-witnessed query vocabulary."""

    def test_builds_expected_descriptor_without_filters(self) -> None:
        built = build_get_account_transactions_v2_request(
            _PORTFOLIO, account_number=_ACCOUNT
        )

        assert built == ResourceRequest(method="GET", path=_EXPECTED_PATH)

    def test_serialises_paging_sort_direction_and_sort_fields(self) -> None:
        filters = AccountTransactionV2ListFilters(
            paging=Paging(page_offset=1, page_size=5),
            sort_direction=SortDirection.ASC,
            sort_fields=[TransactionSortField.BOOKING_DATE],
        )

        built = build_get_account_transactions_v2_request(
            _PORTFOLIO, account_number=_ACCOUNT, filters=filters
        )

        assert built == ResourceRequest(
            method="GET",
            path=_EXPECTED_PATH,
            query_params={
                "pageOffset": "1",
                "pageSize": "5",
                "sortDirection": "ASC",
                "sortFields": ["BOOKING_DATE"],
            },
        )

    def test_the_sort_parameter_is_never_spelled_the_swagger_way(self) -> None:
        """Swagger says ``sortColumns``; the server ignores it and honours Bruno's name.

        See docs/api_official/documentation_issues.md — a request that sent the
        declared name would come back unsorted with a 200, which is the failure
        mode this pins.
        """
        filters = AccountTransactionV2ListFilters(
            sort_fields=[TransactionSortField.VALUE_DATE]
        )

        built = build_get_account_transactions_v2_request(
            _PORTFOLIO, account_number=_ACCOUNT, filters=filters
        )

        assert built.query_params is not None
        assert "sortColumns" not in built.query_params
        assert built.query_params["sortFields"] == ["VALUE_DATE"]

    def test_all_three_sort_fields_serialise_in_order(self) -> None:
        filters = AccountTransactionV2ListFilters(
            sort_fields=[
                TransactionSortField.BOOKING_DATE,
                TransactionSortField.VALUE_DATE,
                TransactionSortField.TRANSACTION_TYPE,
            ]
        )

        built = build_get_account_transactions_v2_request(
            _PORTFOLIO, account_number=_ACCOUNT, filters=filters
        )

        assert built.query_params is not None
        assert built.query_params["sortFields"] == [
            "BOOKING_DATE",
            "VALUE_DATE",
            "TRANSACTION_TYPE",
        ]

    def test_serialises_the_date_window_as_iso_dates(self) -> None:
        """``date`` objects, ISO-formatted — the convention the order filters set."""
        filters = AccountTransactionV2ListFilters(
            date_from=date(2026, 8, 1),
            date_to=date(2026, 8, 13),
        )

        built = build_get_account_transactions_v2_request(
            _PORTFOLIO, account_number=_ACCOUNT, filters=filters
        )

        assert built.query_params is not None
        assert built.query_params["dateFrom"] == "2026-08-01"
        assert built.query_params["dateTo"] == "2026-08-13"

    def test_each_date_bound_serialises_without_the_other(self) -> None:
        """The server filters on either bound alone, so neither may imply the other."""
        from_only = build_get_account_transactions_v2_request(
            _PORTFOLIO,
            account_number=_ACCOUNT,
            filters=AccountTransactionV2ListFilters(date_from=date(2026, 8, 1)),
        )
        to_only = build_get_account_transactions_v2_request(
            _PORTFOLIO,
            account_number=_ACCOUNT,
            filters=AccountTransactionV2ListFilters(date_to=date(2026, 8, 1)),
        )

        assert from_only.query_params is not None
        assert to_only.query_params is not None
        assert from_only.query_params["dateFrom"] == "2026-08-01"
        assert "dateTo" not in from_only.query_params
        assert to_only.query_params["dateTo"] == "2026-08-01"
        assert "dateFrom" not in to_only.query_params

    def test_serialises_the_date_mode(self) -> None:
        filters = AccountTransactionV2ListFilters(
            date_mode=TransactionDateMode.VALUE_DATE
        )

        built = build_get_account_transactions_v2_request(
            _PORTFOLIO, account_number=_ACCOUNT, filters=filters
        )

        assert built.query_params is not None
        assert built.query_params["dateMode"] == "VALUE_DATE"

    def test_serialises_the_executed_transactions_flag(self) -> None:
        filters = AccountTransactionV2ListFilters(show_executed_transactions=True)

        built = build_get_account_transactions_v2_request(
            _PORTFOLIO, account_number=_ACCOUNT, filters=filters
        )

        assert built.query_params is not None
        assert built.query_params["showExecutedTransactions"] == "true"

    def test_a_false_executed_transactions_flag_is_still_sent(self) -> None:
        """The server default is ``true``, so a dropped ``false`` inverts the filter.

        A truthiness-based query builder omits it and the caller silently gets
        every executed transaction back — the failure this pins.
        """
        filters = AccountTransactionV2ListFilters(show_executed_transactions=False)

        built = build_get_account_transactions_v2_request(
            _PORTFOLIO, account_number=_ACCOUNT, filters=filters
        )

        assert built.query_params is not None
        assert built.query_params["showExecutedTransactions"] == "false"

    def test_the_unconfirmed_open_transactions_flag_is_not_on_the_surface(self) -> None:
        """The spike could only witness it accepted, so it is deliberately absent.

        See the Parameter status table in
        docs/api_official/documentation_issues.md.
        """
        assert not hasattr(AccountTransactionV2ListFilters(), "show_open_transactions")

    def test_omitting_the_filters_leaves_the_server_defaults_standing(self) -> None:
        """Every filter the caller does not set is absent from the query string.

        ``dateMode`` and ``showExecutedTransactions`` both carry a server-side
        default; sending the SDK's idea of it unasked would silently pin a
        default the vendor is free to change.
        """
        built = build_get_account_transactions_v2_request(
            _PORTFOLIO,
            account_number=_ACCOUNT,
            filters=AccountTransactionV2ListFilters(),
        )

        assert built.query_params is not None
        omitted = {
            "dateFrom",
            "dateTo",
            "dateMode",
            "showExecutedTransactions",
            "showOpenTransactions",
        }
        assert omitted.isdisjoint(built.query_params)

    def test_paging_is_emitted_as_a_pair(self) -> None:
        """The server rejects either paging parameter sent without the other."""
        filters = AccountTransactionV2ListFilters(paging=Paging(page_offset=6))

        built = build_get_account_transactions_v2_request(
            _PORTFOLIO, account_number=_ACCOUNT, filters=filters
        )

        assert built.query_params is not None
        assert built.query_params["pageOffset"] == "6"
        assert "pageSize" in built.query_params

    def test_descriptor_is_frozen(self) -> None:
        built = build_get_account_transactions_v2_request(
            _PORTFOLIO, account_number=_ACCOUNT
        )

        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(built, "method", "POST")


class TestAccountTransactionV2ListFiltersBounds:
    """Swagger declares the V2 ceilings; the server enforces only some of them.

    The maxima are real (``pageSize`` 1001 and ``pageOffset`` 10000 both answer
    400), the minima are not (``pageSize=0`` answers 200 with an empty list),
    and ``maxItems: 3`` on the sort fields is declared but unenforced. All
    three are validated here on the declared values, so a caller learns about
    an out-of-range page locally instead of silently reading nothing.
    """

    def test_the_declared_page_offset_maximum_is_accepted(self) -> None:
        filters = AccountTransactionV2ListFilters(paging=Paging(page_offset=9999))

        assert filters.paging.page_offset == 9999

    def test_beyond_the_declared_page_offset_maximum_raises(self) -> None:
        with pytest.raises(ValueError, match="page_offset"):
            AccountTransactionV2ListFilters(paging=Paging(page_offset=10000))

    def test_the_declared_page_size_maximum_is_accepted(self) -> None:
        filters = AccountTransactionV2ListFilters(paging=Paging(page_size=999))

        assert filters.paging.page_size == 999

    def test_beyond_the_declared_page_size_maximum_raises(self) -> None:
        with pytest.raises(ValueError, match="page_size"):
            AccountTransactionV2ListFilters(paging=Paging(page_size=1000))

    def test_the_shared_paging_object_is_not_tightened(self) -> None:
        """Only the V2 filters carry the ceiling — other resources page higher."""
        beyond_v2 = Paging(page_offset=10000, page_size=1000)

        assert beyond_v2.page_offset == 10000
        assert beyond_v2.page_size == 1000

    def test_the_declared_sort_field_maximum_is_accepted(self) -> None:
        filters = AccountTransactionV2ListFilters(
            sort_fields=[
                TransactionSortField.BOOKING_DATE,
                TransactionSortField.VALUE_DATE,
                TransactionSortField.TRANSACTION_TYPE,
            ]
        )

        assert filters.sort_fields is not None
        assert len(filters.sort_fields) == 3

    def test_a_fourth_sort_field_raises(self) -> None:
        with pytest.raises(ValueError, match="sort_fields"):
            AccountTransactionV2ListFilters(
                sort_fields=[
                    TransactionSortField.BOOKING_DATE,
                    TransactionSortField.VALUE_DATE,
                    TransactionSortField.TRANSACTION_TYPE,
                    TransactionSortField.BOOKING_DATE,
                ]
            )

    def test_the_two_filter_types_do_not_share_a_sort_parameter(self) -> None:
        """Each version keeps its own sort field: V1 ``sort_columns``, V2 ``sort_fields``."""
        assert not hasattr(AccountTransactionV2ListFilters(), "sort_columns")
        assert not hasattr(AccountTransactionListFilters(), "sort_fields")


class TestIterAllV2PagingHelpers:
    """The guard and the per-page helper that drive the complete-pagination walk."""

    def test_default_paging_passes_the_guard(self) -> None:
        check_iter_all_paging(AccountTransactionV2ListFilters())

    def test_preset_paging_is_rejected(self) -> None:
        filters = AccountTransactionV2ListFilters(paging=Paging(page_offset=5))

        with pytest.raises(ValueError, match="iter_all_v2 manages pagination"):
            check_iter_all_paging(filters)

    def test_a_preset_page_size_alone_is_rejected(self) -> None:
        filters = AccountTransactionV2ListFilters(paging=Paging(page_size=5))

        with pytest.raises(ValueError, match="iter_all_v2 manages pagination"):
            check_iter_all_paging(filters)

    def test_page_ordinals_map_onto_a_row_cursor(self) -> None:
        base = AccountTransactionV2ListFilters()

        offsets = [
            iter_all_page_filters(
                base, page_ordinal=ordinal, page_size=50
            ).paging.page_offset
            for ordinal in (1, 2, 3)
        ]

        assert offsets == [1, 51, 101]

    def test_the_other_filters_carry_over_to_every_page(self) -> None:
        base = AccountTransactionV2ListFilters(
            sort_direction=SortDirection.DESC,
            sort_fields=[TransactionSortField.BOOKING_DATE],
            date_from=date(2026, 8, 1),
        )

        page = iter_all_page_filters(base, page_ordinal=2, page_size=10)

        assert page.sort_direction is SortDirection.DESC
        assert page.sort_fields == [TransactionSortField.BOOKING_DATE]
        assert page.date_from == date(2026, 8, 1)

    def test_a_generated_offset_beyond_the_declared_ceiling_raises(self) -> None:
        """The walk cannot page past the ceiling swagger declares for V2."""
        base = AccountTransactionV2ListFilters()

        with pytest.raises(ValueError, match="page_offset"):
            iter_all_page_filters(base, page_ordinal=12, page_size=999)

    def test_a_page_size_beyond_the_declared_ceiling_raises(self) -> None:
        base = AccountTransactionV2ListFilters()

        with pytest.raises(ValueError, match="page_size"):
            iter_all_page_filters(base, page_ordinal=1, page_size=1000)


def test_prepare_returns_request_and_the_v2_model() -> None:
    req, model = prepare_get_account_transactions_v2(_PORTFOLIO, _ACCOUNT)

    assert req == ResourceRequest(method="GET", path=_EXPECTED_PATH)
    assert model is AccountTransactionsV2Model


def test_prepare_forwards_filters() -> None:
    filters = AccountTransactionV2ListFilters(
        paging=Paging(page_offset=1, page_size=5),
        sort_direction=SortDirection.DESC,
        sort_fields=[TransactionSortField.BOOKING_DATE],
    )

    req, model = prepare_get_account_transactions_v2(
        _PORTFOLIO, _ACCOUNT, filters=filters
    )

    assert req.query_params == {
        "pageOffset": "1",
        "pageSize": "5",
        "sortDirection": "DESC",
        "sortFields": ["BOOKING_DATE"],
    }
    assert model is AccountTransactionsV2Model


def test_prepare_rejects_invalid_segments() -> None:
    with pytest.raises(ValueError, match="portfolio_id.*invalid characters"):
        prepare_get_account_transactions_v2("P/1", _ACCOUNT)

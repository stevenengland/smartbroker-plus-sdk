"""Tests for the shared page-iteration helpers.

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

The helpers are generic over the three unrelated filter dataclasses that carry
paging, so every case runs against all three: an orders filter, a positions
filter and a V2 account-transactions filter. A helper that quietly special-cased
one of them would pass a single-type test and fail here.
"""

from dataclasses import replace
from typing import Callable

import pytest

from smartbroker_plus_sdk import (
    AccountTransactionV2ListFilters,
    OrderDirectionFilter,
    OrderListFilters,
    Paging,
    PositionListFilters,
)
from smartbroker_plus_sdk._resources._page_iteration import (
    PagedFilters,
    check_iter_all_paging,
    is_final_page,
    iter_all_page_filters,
)

_UNIFIED_GUARD_MESSAGE = (
    "iter_all manages pagination; filters must not preset paging "
    "(page_offset/page_size are managed automatically)"
)

_FiltersFactory = Callable[[Paging], PagedFilters]


def _orders_filters(paging: Paging) -> OrderListFilters:
    return OrderListFilters(
        order_direction=OrderDirectionFilter.ALL,
        isin="DE0001234567",  # pragma: allowlist secret
        paging=paging,
    )


def _positions_filters(paging: Paging) -> PositionListFilters:
    return PositionListFilters(sort_columns=["isin"], paging=paging)


def _account_transaction_filters(paging: Paging) -> AccountTransactionV2ListFilters:
    return AccountTransactionV2ListFilters(
        show_executed_transactions=True,
        paging=paging,
    )


_factory = pytest.mark.parametrize(
    "make_filters",
    [_orders_filters, _positions_filters, _account_transaction_filters],
    ids=["orders", "positions", "account_transactions_v2"],
)


class TestPerPageFilters:
    """``iter_all_page_filters`` advances the row cursor, keeping the filter type."""

    @_factory
    def test_returns_the_same_concrete_filter_type(
        self,
        make_filters: _FiltersFactory,
    ) -> None:
        base = make_filters(Paging())

        walked = iter_all_page_filters(base, page_ordinal=1, page_size=20)

        assert walked.__class__ is base.__class__

    @_factory
    def test_carries_every_non_paging_field_through_unchanged(
        self,
        make_filters: _FiltersFactory,
    ) -> None:
        base = make_filters(Paging())

        walked = iter_all_page_filters(base, page_ordinal=3, page_size=20)

        assert replace(walked, paging=Paging()) == base

    @_factory
    @pytest.mark.parametrize(
        ("page_ordinal", "expected_offset"),
        [(1, 1), (2, 26), (3, 51), (10, 226)],
    )
    def test_advances_the_row_offset_by_the_page_size(
        self,
        make_filters: _FiltersFactory,
        page_ordinal: int,
        expected_offset: int,
    ) -> None:
        walked = iter_all_page_filters(
            make_filters(Paging()),
            page_ordinal=page_ordinal,
            page_size=25,
        )

        assert walked.paging == Paging(page_offset=expected_offset, page_size=25)


class TestPresetPagingGuard:
    """``check_iter_all_paging`` rejects paging the caller set for itself."""

    @_factory
    @pytest.mark.parametrize(
        "preset",
        [Paging(page_offset=21), Paging(page_size=50), Paging(2, 5)],
        ids=["offset", "size", "both"],
    )
    def test_rejects_non_default_paging(
        self,
        make_filters: _FiltersFactory,
        preset: Paging,
    ) -> None:
        with pytest.raises(ValueError, match="iter_all manages pagination"):
            check_iter_all_paging(make_filters(preset))

    @_factory
    def test_names_the_offending_fields_so_the_message_is_actionable(
        self,
        make_filters: _FiltersFactory,
    ) -> None:
        with pytest.raises(ValueError) as raised:
            check_iter_all_paging(make_filters(Paging(page_offset=21)))

        assert str(raised.value) == _UNIFIED_GUARD_MESSAGE

    @_factory
    def test_accepts_default_paging(self, make_filters: _FiltersFactory) -> None:
        check_iter_all_paging(make_filters(Paging()))


class TestFinalPageRule:
    """The termination rule reads the page's shape and nothing else."""

    def test_a_page_holding_what_was_asked_for_is_not_the_last(self) -> None:
        assert is_final_page(20, page_size=20) is False

    def test_a_page_holding_less_than_was_asked_for_is_the_last(self) -> None:
        assert is_final_page(19, page_size=20) is True

    def test_an_empty_page_is_the_last(self) -> None:
        assert is_final_page(0, page_size=20) is True

    def test_a_collection_ending_on_a_page_boundary_ends_on_the_empty_page(
        self,
    ) -> None:
        page_size = 20
        full_pages = [20, 20]

        assert [is_final_page(held, page_size=page_size) for held in full_pages] == [
            False,
            False,
        ]
        assert is_final_page(0, page_size=page_size) is True

    def test_a_page_holding_more_than_was_asked_for_is_not_the_last(self) -> None:
        assert is_final_page(21, page_size=20) is False

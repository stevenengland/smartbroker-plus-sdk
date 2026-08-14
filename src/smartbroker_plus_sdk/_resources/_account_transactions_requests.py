"""Sync-pure request helpers for the Account Transactions resource.

All functions are pure over inputs apart from a debug log and the V1 deprecation
warning: no I/O, no httpx, no await. The deprecation constant and its helper live
here because both the sync and the async resource share this module, so the two
twins raise one message rather than a copy each.

See ``_portfolios_requests.py`` for the full pattern-setter conventions
(issue #77 / PRD #65).
"""

import logging
import warnings
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Optional

from smartbroker_plus_sdk._models._account_transactions import (
    AccountTransactions as AccountTransactionsModel,
)
from smartbroker_plus_sdk._models._account_transactions_v2 import (
    AccountTransactionsV2 as AccountTransactionsV2Model,
)
from smartbroker_plus_sdk._models._common import (
    SortDirection,
    TransactionDateMode,
    TransactionSortField,
)
from smartbroker_plus_sdk._models._paging import Paging
from smartbroker_plus_sdk._resources._b2b_base import _B2B_BASE_PATH, _B2B_V2_BASE_PATH
from smartbroker_plus_sdk._resources._request import ResourceRequest
from smartbroker_plus_sdk._resources._validation import validate_path_segment

logger = logging.getLogger(__name__)

_PORTFOLIO_ID_LABEL = "portfolio_id"
_ACCOUNT_ID_LABEL = "account_id"
_ACCOUNT_NUMBER_LABEL = "account_number"

# Declared by swagger for the V2 endpoint only (b2b-api-docs.yaml, the
# ``pageOffset``/``pageSize``/``sortColumns`` parameter blocks). The shared
# ``Paging`` object stays untightened — other resources page beyond these.
_MAX_V2_PAGE_OFFSET = 9999
_MAX_V2_PAGE_SIZE = 999
_MAX_V2_SORT_FIELDS = 3

# The 05/2026 b2b swagger marks the V1 account-transactions endpoint the SDK
# wraps as deprecated, while the vendor's bruno collection still ships it and
# the server still answers it. The message therefore reports the marker and
# points at the successor without claiming a sunset the vendor never announced.
_V1_DEPRECATION = (
    "get_account_transactions reads the V1 account-transactions endpoint, "
    "which the vendor's API description marks 'deprecated: true'. Call "
    "get_account_transactions_v2 instead: it reads the V2 endpoint and "
    "returns the same transactions with the account, counterparty and "
    "security detail the V1 record omits. The V1 endpoint still answers "
    "today, and the vendor has announced no sunset date."
)

# warn_v1_deprecated (1) -> the resource method (2) -> the caller (3).
_CALLER_STACKLEVEL = 3


def warn_v1_deprecated() -> None:
    """Emit the V1 account-transactions DeprecationWarning at the call site."""
    warnings.warn(_V1_DEPRECATION, DeprecationWarning, stacklevel=_CALLER_STACKLEVEL)


@dataclass(frozen=True)
class AccountTransactionListFilters:
    """Query parameters for account transaction list endpoints."""

    paging: Paging = field(default_factory=Paging)
    sort_direction: Optional[SortDirection] = None
    sort_columns: Optional[list[str]] = None


@dataclass(frozen=True)
class AccountTransactionV2ListFilters:
    """Query parameters for the V2 account transaction list endpoint.

    Named apart from the V1 ``AccountTransactionListFilters`` because the two
    differ on the wire: V2 sorts through ``sortFields``, typed to
    :class:`TransactionSortField`, where V1 sends free-form ``sortColumns``.

    The maxima are the ones swagger declares for this endpoint, checked here
    rather than left to the server so an out-of-range page fails locally
    instead of as a vendor 400. The minima belong to the shared
    :class:`Paging`, which rejects a non-positive offset or size before this
    class sees it.

    Every filter is optional and omitted from the query string when unset, so
    the server's own defaults stand for anything the caller does not ask for.

    Args:
        paging: Row-cursor pagination, bounded to the declared V2 ceilings.
        sort_direction: Ascending or descending.
        sort_fields: Up to three columns to sort by, in precedence order.
        date_from: Earliest date to include, inclusive.
        date_to: Latest date to include, inclusive.
        date_mode: Which date the window applies to. Left unset, the server
            applies its own ``BOOKING_DATE`` default.
        show_executed_transactions: Whether executed transactions are
            included. Left unset, the server includes them.

    Raises:
        ValueError: If the paging exceeds the declared V2 ceilings, or more
            than three sort fields are given.
    """

    paging: Paging = field(default_factory=Paging)
    sort_direction: Optional[SortDirection] = None
    sort_fields: Optional[list[TransactionSortField]] = None
    date_from: Optional[date] = None
    date_to: Optional[date] = None
    date_mode: Optional[TransactionDateMode] = None
    show_executed_transactions: Optional[bool] = None

    def __post_init__(self) -> None:
        if self.paging.page_offset > _MAX_V2_PAGE_OFFSET:
            raise ValueError(
                f"page_offset must be <= {_MAX_V2_PAGE_OFFSET}, "
                f"got {self.paging.page_offset}",
            )
        if self.paging.page_size > _MAX_V2_PAGE_SIZE:
            raise ValueError(
                f"page_size must be <= {_MAX_V2_PAGE_SIZE}, "
                f"got {self.paging.page_size}",
            )
        if self.sort_fields is not None and len(self.sort_fields) > _MAX_V2_SORT_FIELDS:
            raise ValueError(
                f"sort_fields accepts at most {_MAX_V2_SORT_FIELDS} entries, "
                f"got {len(self.sort_fields)}",
            )


def check_iter_all_paging(filters: AccountTransactionV2ListFilters) -> None:
    """Reject caller-preset paging — ``iter_all_v2`` manages pagination itself.

    Raises:
        ValueError: When ``filters.paging`` differs from the default ``Paging()``.
    """
    if filters.paging != Paging():
        raise ValueError(
            "iter_all_v2 manages pagination; filters.paging must be the "
            + "default Paging()",
        )


def iter_all_page_filters(
    filters: AccountTransactionV2ListFilters,
    *,
    page_ordinal: int,
    page_size: int,
) -> AccountTransactionV2ListFilters:
    """Compute the per-page filters for the ``page_ordinal``-th walked page.

    Ordinals count pages from 1; the vendor's ``pageOffset`` counts rows, so
    the emitted sequence advances by ``page_size``. :meth:`Paging.for_page`
    owns that conversion, and the V2 ceilings declared on
    :class:`AccountTransactionV2ListFilters` reject an out-of-range page here,
    before it reaches the wire.

    Raises:
        ValueError: When the page would exceed the declared V2 paging ceilings.
    """
    return replace(filters, paging=Paging.for_page(page_ordinal, page_size))


def account_transactions_path(portfolio_id: str, account_id: str) -> str:
    """Build the URL path for the account transactions endpoint."""
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    validate_path_segment(account_id, _ACCOUNT_ID_LABEL)
    return (
        f"{_B2B_BASE_PATH}/portfolios/{portfolio_id}/accounttransactions/{account_id}"
    )


def build_get_account_transactions_request(
    portfolio_id: str,
    account_id: str,
    filters: Optional[AccountTransactionListFilters] = None,
) -> ResourceRequest:
    """Describe ``GET /b2b/api/v1/portfolios/{id}/accounttransactions/{id}``."""
    return ResourceRequest(
        method="GET",
        path=account_transactions_path(portfolio_id, account_id),
        query_params=_build_query_params(filters),
    )


def prepare_get_account_transactions(
    portfolio_id: str,
    account_id: str,
    filters: Optional[AccountTransactionListFilters] = None,
) -> tuple[ResourceRequest, type[AccountTransactionsModel]]:
    """Prepare the ``account_transactions.get_account_transactions`` request.

    Pure over inputs apart from a debug log. Returns the request and the
    ``AccountTransactions`` response-model class the resource method passes to
    ``request``.

    Raises:
        ValueError: When ``portfolio_id`` or ``account_id`` contains unsafe
            characters.
    """
    logger.debug(
        "Listing account transactions for portfolio %s, account %s",
        portfolio_id,
        account_id,
    )
    return (
        build_get_account_transactions_request(portfolio_id, account_id, filters),
        AccountTransactionsModel,
    )


def account_transactions_v2_path(portfolio_id: str, account_number: str) -> str:
    """Build the URL path for the V2 account transactions endpoint.

    The account segment is the cash settlement account number — the securities
    account number yields a 400, as the sandbox probe records.
    """
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    validate_path_segment(account_number, _ACCOUNT_NUMBER_LABEL)
    return (
        f"{_B2B_V2_BASE_PATH}/portfolios/{portfolio_id}"
        + f"/account/{account_number}/transactions"
    )


def build_get_account_transactions_v2_request(
    portfolio_id: str,
    account_number: str,
    filters: Optional[AccountTransactionV2ListFilters] = None,
) -> ResourceRequest:
    """Describe ``GET /b2b/api/v2/portfolios/{id}/account/{number}/transactions``."""
    return ResourceRequest(
        method="GET",
        path=account_transactions_v2_path(portfolio_id, account_number),
        query_params=_build_v2_query_params(filters),
    )


def prepare_get_account_transactions_v2(
    portfolio_id: str,
    account_number: str,
    filters: Optional[AccountTransactionV2ListFilters] = None,
) -> tuple[ResourceRequest, type[AccountTransactionsV2Model]]:
    """Prepare the ``account_transactions.get_account_transactions_v2`` request.

    Pure over inputs apart from a debug log. Returns the request and the
    ``AccountTransactionsV2`` response-model class the resource method passes
    to ``request``.

    Raises:
        ValueError: When ``portfolio_id`` or ``account_number`` contains unsafe
            characters.
    """
    logger.debug(
        "Listing V2 account transactions for portfolio %s, account %s",
        portfolio_id,
        account_number,
    )
    return (
        build_get_account_transactions_v2_request(
            portfolio_id, account_number, filters
        ),
        AccountTransactionsV2Model,
    )


def _build_query_params(
    filters: Optional[AccountTransactionListFilters],
) -> Optional[dict[str, str | list[str]]]:
    if filters is None:
        return None
    query: dict[str, str | list[str]] = {}
    query.update(filters.paging.to_query_params())
    if filters.sort_direction is not None:
        query["sortDirection"] = filters.sort_direction.value
    if filters.sort_columns is not None:
        query["sortColumns"] = filters.sort_columns
    return query


def _build_v2_query_params(
    filters: Optional[AccountTransactionV2ListFilters],
) -> Optional[dict[str, str | list[str]]]:
    if filters is None:
        return None
    query: dict[str, str | list[str]] = {}
    query.update(filters.paging.to_query_params())
    if filters.sort_direction is not None:
        query["sortDirection"] = filters.sort_direction.value
    if filters.sort_fields is not None:
        query["sortFields"] = [field_name.value for field_name in filters.sort_fields]
    if filters.date_from is not None:
        query["dateFrom"] = filters.date_from.isoformat()
    if filters.date_to is not None:
        query["dateTo"] = filters.date_to.isoformat()
    if filters.date_mode is not None:
        query["dateMode"] = filters.date_mode.value
    if filters.show_executed_transactions is not None:
        query["showExecutedTransactions"] = str(
            filters.show_executed_transactions
        ).lower()
    return query

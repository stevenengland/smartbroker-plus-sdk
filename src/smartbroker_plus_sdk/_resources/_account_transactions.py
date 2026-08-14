# GENERATED FROM _account_transactions_async.py — DO NOT EDIT.
# Run `python tools/unasync.py` to regenerate after editing the source.
"""Account Transactions resource — list account transaction history."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Optional

from smartbroker_plus_sdk._models._account_transactions import (
    AccountTransactions as AccountTransactionsModel,
)
from smartbroker_plus_sdk._models._account_transactions_v2 import (
    AccountTransactionsV2 as AccountTransactionsV2Model,
    AccountTransactionV2,
)
from smartbroker_plus_sdk._resources._account_transactions_requests import (
    AccountTransactionListFilters,
    AccountTransactionV2ListFilters,
    check_iter_all_paging,
    iter_all_page_filters,
    prepare_get_account_transactions,
    prepare_get_account_transactions_v2,
    warn_v1_deprecated,
)
from smartbroker_plus_sdk._transport._http_transport import HttpTransport


class AccountTransactions:
    """Resource for the Account Transactions API endpoints."""

    def __init__(self, http: HttpTransport) -> None:
        self._http = http

    def get_account_transactions(
        self,
        portfolio_id: str,
        account_id: str,
        *,
        filters: Optional[AccountTransactionListFilters] = None,
    ) -> AccountTransactionsModel:
        """List all transactions for an account through the V1 endpoint.

        Deprecated: the vendor marks this endpoint ``deprecated: true``. Call
        :meth:`get_account_transactions_v2` instead; this method emits a
        ``DeprecationWarning`` and is otherwise unchanged.

        Args:
            portfolio_id: The portfolio identifier.
            account_id: The cash settlement account number, surfaced identically
                by ``Portfolio.accounts[].account_id`` and
                ``CustomerProfileAccountNumbers.account_number``. The parameter
                keeps its ``account_id`` name for source compatibility.
            filters: Optional pagination and sorting parameters.

        Returns:
            Account transactions response.
        """
        warn_v1_deprecated()
        req, model = prepare_get_account_transactions(portfolio_id, account_id, filters)
        return self._http.request(
            req.method,
            req.path,
            response_model=model,
            query_params=req.query_params,
        )

    def get_account_transactions_v2(
        self,
        portfolio_id: str,
        account_number: str,
        *,
        filters: Optional[AccountTransactionV2ListFilters] = None,
    ) -> AccountTransactionsV2Model:
        """List all transactions for an account through the V2 endpoint.

        The V2 record nests the account, counterparty and security blocks the
        flat V1 row leaves out. The V1 method is unaffected and keeps its own
        signature and return type.

        Args:
            portfolio_id: The portfolio identifier.
            account_number: The cash settlement account number
                (``Portfolio.accounts[].account_id``). The securities account
                number is rejected by the vendor.
            filters: Optional pagination and sorting parameters.

        Returns:
            V2 account transactions response.
        """
        req, model = prepare_get_account_transactions_v2(
            portfolio_id, account_number, filters
        )
        return self._http.request(
            req.method,
            req.path,
            response_model=model,
            query_params=req.query_params,
        )

    def iter_all_v2(
        self,
        portfolio_id: str,
        account_number: str,
        *,
        filters: Optional[AccountTransactionV2ListFilters] = None,
        page_size: int = 100,
    ) -> Iterator[AccountTransactionV2]:
        """Yield every V2 account transaction across all pages.

        One ``GET`` is issued per page, walking the vendor's row cursor until
        the result set is exhausted. Exhaustion is driven by ``total_rows``;
        an empty page ends the walk as well, which is what carries a server
        that leaves the count unset.

        Args:
            portfolio_id: The portfolio identifier.
            account_number: The cash settlement account number.
            filters: Base query filters; must not preset paging.
            page_size: Number of transactions to fetch per page.

        Yields:
            Each transaction of the result set, in server order.

        Raises:
            ValueError: When ``filters`` presets paging, or when the page size
                or a generated page offset exceeds the declared V2 ceilings.
        """
        base = filters or AccountTransactionV2ListFilters()
        check_iter_all_paging(base)
        page_ordinal = 1
        rows_seen = 0
        while True:
            page = self.get_account_transactions_v2(
                portfolio_id,
                account_number,
                filters=iter_all_page_filters(
                    base, page_ordinal=page_ordinal, page_size=page_size
                ),
            )
            rows = page.account_transaction_list
            for row in rows:
                yield row
            if not rows:
                return
            rows_seen += len(rows)
            if page.total_rows is not None and rows_seen >= page.total_rows:
                return
            page_ordinal += 1

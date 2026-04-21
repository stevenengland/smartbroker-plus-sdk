"""V2 Orders resource — portfolio-scoped order listing with partial execution summaries."""

import logging

from smartbroker_plus_api._models._orders import Orders as OrdersModel
from smartbroker_plus_api._resources._validation import validate_path_segment
from smartbroker_plus_api._resources._orders_common import (
    OrderListFilters,
    build_list_params,
)
from smartbroker_plus_api._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)

logger = logging.getLogger(__name__)

_GET = "GET"
_OPEN = "open"
_EXECUTED = "executed"
_ALL = "all"
_PORTFOLIO_ID_LABEL = "portfolio_id"


def _list_path(portfolio_id: str, segment: str) -> str:
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    return f"/v2/portfolios/{portfolio_id}/orders/{segment}"


class OrdersV2:
    """Sync V2 resource for portfolio order listing with partial execution summaries."""

    def __init__(self, http: HttpTransport) -> None:
        self._http = http

    def get_open_orders(
        self,
        portfolio_id: str,
        filters: OrderListFilters,
    ) -> OrdersModel:
        """List open orders for a portfolio (V2).

        Args:
            portfolio_id: The portfolio identifier.
            filters: Query filters (direction, states, pagination, etc.).

        Returns:
            Paginated orders response, including partialExecutionSummaries when present.
        """
        logger.debug("V2 listing open orders for portfolio %s", portfolio_id)
        return self._http.request(
            _GET,
            _list_path(portfolio_id, _OPEN),
            response_model=OrdersModel,
            query_params=build_list_params(filters),
        )

    def get_executed_orders(
        self,
        portfolio_id: str,
        filters: OrderListFilters,
    ) -> OrdersModel:
        """List executed orders for a portfolio (V2).

        Args:
            portfolio_id: The portfolio identifier.
            filters: Query filters (direction, states, pagination, etc.).

        Returns:
            Paginated orders response, including partialExecutionSummaries when present.
        """
        logger.debug("V2 listing executed orders for portfolio %s", portfolio_id)
        return self._http.request(
            _GET,
            _list_path(portfolio_id, _EXECUTED),
            response_model=OrdersModel,
            query_params=build_list_params(filters),
        )

    def get_open_and_executed_orders(
        self,
        portfolio_id: str,
        filters: OrderListFilters,
    ) -> OrdersModel:
        """List all orders (open and executed) for a portfolio (V2).

        Args:
            portfolio_id: The portfolio identifier.
            filters: Query filters (direction, states, pagination, etc.).

        Returns:
            Paginated orders response, including partialExecutionSummaries when present.
        """
        logger.debug("V2 listing all orders for portfolio %s", portfolio_id)
        return self._http.request(
            _GET,
            _list_path(portfolio_id, _ALL),
            response_model=OrdersModel,
            query_params=build_list_params(filters),
        )


class AsyncOrdersV2:
    """Async V2 resource for portfolio order listing with partial execution summaries."""

    def __init__(self, http: AsyncHttpTransport) -> None:
        self._http = http

    async def get_open_orders(
        self,
        portfolio_id: str,
        filters: OrderListFilters,
    ) -> OrdersModel:
        """List open orders for a portfolio (V2).

        Args:
            portfolio_id: The portfolio identifier.
            filters: Query filters (direction, states, pagination, etc.).

        Returns:
            Paginated orders response, including partialExecutionSummaries when present.
        """
        logger.debug("V2 listing open orders for portfolio %s", portfolio_id)
        return await self._http.request(
            _GET,
            _list_path(portfolio_id, _OPEN),
            response_model=OrdersModel,
            query_params=build_list_params(filters),
        )

    async def get_executed_orders(
        self,
        portfolio_id: str,
        filters: OrderListFilters,
    ) -> OrdersModel:
        """List executed orders for a portfolio (V2).

        Args:
            portfolio_id: The portfolio identifier.
            filters: Query filters (direction, states, pagination, etc.).

        Returns:
            Paginated orders response, including partialExecutionSummaries when present.
        """
        logger.debug("V2 listing executed orders for portfolio %s", portfolio_id)
        return await self._http.request(
            _GET,
            _list_path(portfolio_id, _EXECUTED),
            response_model=OrdersModel,
            query_params=build_list_params(filters),
        )

    async def get_open_and_executed_orders(
        self,
        portfolio_id: str,
        filters: OrderListFilters,
    ) -> OrdersModel:
        """List all orders (open and executed) for a portfolio (V2).

        Args:
            portfolio_id: The portfolio identifier.
            filters: Query filters (direction, states, pagination, etc.).

        Returns:
            Paginated orders response, including partialExecutionSummaries when present.
        """
        logger.debug("V2 listing all orders for portfolio %s", portfolio_id)
        return await self._http.request(
            _GET,
            _list_path(portfolio_id, _ALL),
            response_model=OrdersModel,
            query_params=build_list_params(filters),
        )

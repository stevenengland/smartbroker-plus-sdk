"""Order Modifications resource — discover, preview, apply, and audit order changes."""

import logging
from collections.abc import Awaitable
from typing import Callable, Optional, TypeVar

from smartbroker_plus_sdk._error_mapping import (
    async_cascade_two_factor_request,
    cascade_two_factor_request,
)
from smartbroker_plus_sdk._models._modifications import (
    CalculatedModificationValuesResponse,
    ModificationCalculationRequest,
    ModificationHistory,
    ModificationProperties,
    ModificationRequest,
)
from smartbroker_plus_sdk._models._orders import Order
from smartbroker_plus_sdk._resources._order_modifications_requests import (
    build_calculate_modification_request,
    build_get_modification_history_request,
    build_get_modification_properties_request,
    build_modify_order_request,
)
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)
from smartbroker_plus_sdk._transport._two_factor_guard import (
    AsyncTwoFactorGuardedHttpTransport,
    TwoFactorGuardedHttpTransport,
)

logger = logging.getLogger(__name__)

_AsyncRefresher = Callable[[], Awaitable[object]]

_GuardedResult = TypeVar("_GuardedResult")


class OrderModifications:
    """Sync resource for the Order Modifications API endpoints."""

    def __init__(
        self,
        http: HttpTransport,
        http_guard: TwoFactorGuardedHttpTransport,
        bearer_is_stale: Optional[Callable[[], bool]] = None,
        bearer_refresher: Optional[Callable[[], object]] = None,
    ) -> None:
        self._http = http
        self._http_guard = http_guard
        self._bearer_is_stale = bearer_is_stale
        self._bearer_refresher = bearer_refresher

    def get_modification_properties(
        self,
        portfolio_id: str,
        order_number: str,
    ) -> ModificationProperties:
        """Retrieve modifiable fields and capabilities for an order.

        Args:
            portfolio_id: The portfolio identifier.
            order_number: The order number to inspect.

        Returns:
            Modification properties including current values and capabilities.
        """
        logger.debug(
            "Getting modification properties for order %s in portfolio %s",
            order_number,
            portfolio_id,
        )
        req = build_get_modification_properties_request(portfolio_id, order_number)
        return self._http.request(
            req.method, req.path, response_model=ModificationProperties
        )

    def calculate_modification(
        self,
        portfolio_id: str,
        order_number: str,
        request: ModificationCalculationRequest,
    ) -> CalculatedModificationValuesResponse:
        """Preview the impact of a modification before applying it.

        Args:
            portfolio_id: The portfolio identifier.
            order_number: The order number to preview modification for.
            request: Modification parameters to calculate.

        Returns:
            Calculated modification values including exante request ID.
        """
        logger.debug(
            "Calculating modification for order %s in portfolio %s",
            order_number,
            portfolio_id,
        )
        req = build_calculate_modification_request(portfolio_id, order_number, request)
        return self._http.request(
            req.method,
            req.path,
            response_model=CalculatedModificationValuesResponse,
            json_body=req.json_body,
        )

    def modify_order(
        self,
        portfolio_id: str,
        order_number: str,
        request: ModificationRequest,
    ) -> Order:
        """Apply a modification to an open order with transparent 2FA acquisition.

        Args:
            portfolio_id: The portfolio identifier.
            order_number: The order number to modify.
            request: Assembled modification request (order data, calculated values,
                and new field values).

        Returns:
            The updated order.

        Raises:
            ValueError: When exanteRequestid is missing or empty.
            TwoFactorError: When 2FA approval fails or times out.
        """
        logger.debug("Modifying order %s in portfolio %s", order_number, portfolio_id)
        req = build_modify_order_request(portfolio_id, order_number, request)
        return self._guarded(
            lambda: self._http_guard.request(
                req.method, req.path, response_model=Order, json_body=req.json_body
            )
        )

    def get_modification_history(
        self,
        portfolio_id: str,
        order_number: str,
    ) -> ModificationHistory:
        """Retrieve the modification audit trail for an order.

        Args:
            portfolio_id: The portfolio identifier.
            order_number: The order number to retrieve history for.

        Returns:
            Modification history including current order data and past requests.
        """
        logger.debug(
            "Getting modification history for order %s in portfolio %s",
            order_number,
            portfolio_id,
        )
        req = build_get_modification_history_request(portfolio_id, order_number)
        return self._http.request(
            req.method, req.path, response_model=ModificationHistory
        )

    def _guarded(self, attempt: Callable[[], _GuardedResult]) -> _GuardedResult:
        if self._bearer_is_stale is not None and self._bearer_refresher is not None:
            return cascade_two_factor_request(
                attempt, self._bearer_is_stale, self._bearer_refresher
            )
        return attempt()


class AsyncOrderModifications:
    """Async resource for the Order Modifications API endpoints."""

    def __init__(
        self,
        http: AsyncHttpTransport,
        http_guard: AsyncTwoFactorGuardedHttpTransport,
        bearer_is_stale: Optional[Callable[[], bool]] = None,
        bearer_refresher: Optional[_AsyncRefresher] = None,
    ) -> None:
        self._http = http
        self._http_guard = http_guard
        self._bearer_is_stale = bearer_is_stale
        self._bearer_refresher = bearer_refresher

    async def get_modification_properties(
        self,
        portfolio_id: str,
        order_number: str,
    ) -> ModificationProperties:
        """Retrieve modifiable fields and capabilities for an order.

        Args:
            portfolio_id: The portfolio identifier.
            order_number: The order number to inspect.

        Returns:
            Modification properties including current values and capabilities.
        """
        logger.debug(
            "Getting modification properties for order %s in portfolio %s",
            order_number,
            portfolio_id,
        )
        req = build_get_modification_properties_request(portfolio_id, order_number)
        return await self._http.request(
            req.method, req.path, response_model=ModificationProperties
        )

    async def calculate_modification(
        self,
        portfolio_id: str,
        order_number: str,
        request: ModificationCalculationRequest,
    ) -> CalculatedModificationValuesResponse:
        """Preview the impact of a modification before applying it.

        Args:
            portfolio_id: The portfolio identifier.
            order_number: The order number to preview modification for.
            request: Modification parameters to calculate.

        Returns:
            Calculated modification values including exante request ID.
        """
        logger.debug(
            "Calculating modification for order %s in portfolio %s",
            order_number,
            portfolio_id,
        )
        req = build_calculate_modification_request(portfolio_id, order_number, request)
        return await self._http.request(
            req.method,
            req.path,
            response_model=CalculatedModificationValuesResponse,
            json_body=req.json_body,
        )

    async def modify_order(
        self,
        portfolio_id: str,
        order_number: str,
        request: ModificationRequest,
    ) -> Order:
        """Apply a modification to an open order with transparent 2FA acquisition.

        Args:
            portfolio_id: The portfolio identifier.
            order_number: The order number to modify.
            request: Assembled modification request (order data, calculated values,
                and new field values).

        Returns:
            The updated order.

        Raises:
            ValueError: When exanteRequestid is missing or empty.
            TwoFactorError: When 2FA approval fails or times out.
        """
        logger.debug("Modifying order %s in portfolio %s", order_number, portfolio_id)
        req = build_modify_order_request(portfolio_id, order_number, request)
        return await self._guarded(
            lambda: self._http_guard.request(
                req.method, req.path, response_model=Order, json_body=req.json_body
            )
        )

    async def get_modification_history(
        self,
        portfolio_id: str,
        order_number: str,
    ) -> ModificationHistory:
        """Retrieve the modification audit trail for an order.

        Args:
            portfolio_id: The portfolio identifier.
            order_number: The order number to retrieve history for.

        Returns:
            Modification history including current order data and past requests.
        """
        logger.debug(
            "Getting modification history for order %s in portfolio %s",
            order_number,
            portfolio_id,
        )
        req = build_get_modification_history_request(portfolio_id, order_number)
        return await self._http.request(
            req.method, req.path, response_model=ModificationHistory
        )

    async def _guarded(
        self, attempt: Callable[[], Awaitable[_GuardedResult]]
    ) -> _GuardedResult:
        if self._bearer_is_stale is not None and self._bearer_refresher is not None:
            return await async_cascade_two_factor_request(
                attempt, self._bearer_is_stale, self._bearer_refresher
            )
        return await attempt()

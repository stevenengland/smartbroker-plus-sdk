"""Order Modifications resource — discover, preview, apply, and audit order changes."""

from collections.abc import Awaitable
from typing import Callable, Optional

from smartbroker_plus_sdk._models._modifications import (
    CalculatedModificationValuesResponse,
    ModificationCalculationRequest,
    ModificationHistory,
    ModificationProperties,
    ModificationRequest,
)
from smartbroker_plus_sdk._models._orders import Order
from smartbroker_plus_sdk._resources._guarded_resource import (
    AsyncGuardedResourceMixin,
    GuardedResourceMixin,
)
from smartbroker_plus_sdk._resources._order_modifications_requests import (
    prepare_calculate_modification,
    prepare_get_modification_history,
    prepare_get_modification_properties,
    prepare_modify_order,
)
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)
from smartbroker_plus_sdk._transport._two_factor_guard import (
    AsyncTwoFactorGuardedHttpTransport,
    TwoFactorGuardedHttpTransport,
)

_AsyncRefresher = Callable[[], Awaitable[object]]


class OrderModifications(GuardedResourceMixin):
    """Sync resource for the Order Modifications API endpoints."""

    def __init__(
        self,
        http: HttpTransport,
        http_guard: TwoFactorGuardedHttpTransport,
        bearer_is_stale: Optional[Callable[[], bool]] = None,
        bearer_refresher: Optional[Callable[[], object]] = None,
    ) -> None:
        super().__init__(http_guard, bearer_is_stale, bearer_refresher)
        self._http = http

    def get_modification_properties(
        self,
        portfolio_id: str,
        order_id: str,
    ) -> ModificationProperties:
        """Retrieve modifiable fields and capabilities for an order.

        Args:
            portfolio_id: The portfolio identifier.
            order_id: The order ID to inspect.

        Returns:
            Modification properties including current values and capabilities.
        """
        req, model = prepare_get_modification_properties(portfolio_id, order_id)
        return self._http.request(req.method, req.path, response_model=model)

    def calculate_modification(
        self,
        portfolio_id: str,
        order_id: str,
        request: ModificationCalculationRequest,
    ) -> CalculatedModificationValuesResponse:
        """Preview the impact of a modification before applying it.

        Args:
            portfolio_id: The portfolio identifier.
            order_id: The order ID to preview modification for.
            request: Modification parameters to calculate.

        Returns:
            Calculated modification values including exante request ID.
        """
        req, model = prepare_calculate_modification(portfolio_id, order_id, request)
        return self._http.request(
            req.method,
            req.path,
            response_model=model,
            json_body=req.json_body,
        )

    def modify_order(
        self,
        portfolio_id: str,
        order_id: str,
        request: ModificationRequest,
    ) -> Order:
        """Apply a modification to an open order with transparent 2FA acquisition.

        Args:
            portfolio_id: The portfolio identifier.
            order_id: The order ID to modify.
            request: Assembled modification request (order data, calculated values,
                and new field values).

        Returns:
            The updated order.

        Raises:
            ValueError: When exanteRequestid is missing or empty.
            TwoFactorError: When 2FA approval fails or times out.
        """
        req, model = prepare_modify_order(portfolio_id, order_id, request)
        return self._guarded(
            lambda: self._http_guard.request(
                req.method, req.path, response_model=model, json_body=req.json_body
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
        req, model = prepare_get_modification_history(portfolio_id, order_number)
        return self._http.request(req.method, req.path, response_model=model)


class AsyncOrderModifications(AsyncGuardedResourceMixin):
    """Async resource for the Order Modifications API endpoints."""

    def __init__(
        self,
        http: AsyncHttpTransport,
        http_guard: AsyncTwoFactorGuardedHttpTransport,
        bearer_is_stale: Optional[Callable[[], bool]] = None,
        bearer_refresher: Optional[_AsyncRefresher] = None,
    ) -> None:
        super().__init__(http_guard, bearer_is_stale, bearer_refresher)
        self._http = http

    async def get_modification_properties(
        self,
        portfolio_id: str,
        order_id: str,
    ) -> ModificationProperties:
        """Retrieve modifiable fields and capabilities for an order.

        Args:
            portfolio_id: The portfolio identifier.
            order_id: The order ID to inspect.

        Returns:
            Modification properties including current values and capabilities.
        """
        req, model = prepare_get_modification_properties(portfolio_id, order_id)
        return await self._http.request(req.method, req.path, response_model=model)

    async def calculate_modification(
        self,
        portfolio_id: str,
        order_id: str,
        request: ModificationCalculationRequest,
    ) -> CalculatedModificationValuesResponse:
        """Preview the impact of a modification before applying it.

        Args:
            portfolio_id: The portfolio identifier.
            order_id: The order ID to preview modification for.
            request: Modification parameters to calculate.

        Returns:
            Calculated modification values including exante request ID.
        """
        req, model = prepare_calculate_modification(portfolio_id, order_id, request)
        return await self._http.request(
            req.method,
            req.path,
            response_model=model,
            json_body=req.json_body,
        )

    async def modify_order(
        self,
        portfolio_id: str,
        order_id: str,
        request: ModificationRequest,
    ) -> Order:
        """Apply a modification to an open order with transparent 2FA acquisition.

        Args:
            portfolio_id: The portfolio identifier.
            order_id: The order ID to modify.
            request: Assembled modification request (order data, calculated values,
                and new field values).

        Returns:
            The updated order.

        Raises:
            ValueError: When exanteRequestid is missing or empty.
            TwoFactorError: When 2FA approval fails or times out.
        """
        req, model = prepare_modify_order(portfolio_id, order_id, request)
        return await self._guarded(
            lambda: self._http_guard.request(
                req.method, req.path, response_model=model, json_body=req.json_body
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
        req, model = prepare_get_modification_history(portfolio_id, order_number)
        return await self._http.request(req.method, req.path, response_model=model)

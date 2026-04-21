"""Order Modifications resource — discover, preview, apply, and audit order changes."""

import logging
from collections.abc import Awaitable
from typing import Callable, Optional, Union

from smartbroker_plus_api._auth._two_factor import AsyncTwoFactorClient, TwoFactorClient
from smartbroker_plus_api._models._modifications import (
    CalculatedModificationValuesResponse,
    ModificationCalculationRequest,
    ModificationHistory,
    ModificationProperties,
    ModificationRequest,
)
from smartbroker_plus_api._models._orders import Order
from smartbroker_plus_api._resources._validation import validate_path_segment
from smartbroker_plus_api._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)


logger = logging.getLogger(__name__)

_GET = "GET"
_POST = "POST"
_TWO_FA_HEADER = "X-2FA-TOKEN"
_PORTFOLIO_ID_LABEL = "portfolio_id"
_ORDER_NUMBER_LABEL = "order_number"
_TWO_FA_REQUIRED_MSG = "2FA client and bearer token source are required"

_AsyncTokenSource = Callable[[], Union[str, Awaitable[str]]]


def _mod_properties_path(portfolio_id: str, order_number: str) -> str:
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    validate_path_segment(order_number, _ORDER_NUMBER_LABEL)
    return (
        f"/v1/portfolios/{portfolio_id}/orders/{order_number}/modification-properties"
    )


def _calc_mod_path(portfolio_id: str, order_number: str) -> str:
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    validate_path_segment(order_number, _ORDER_NUMBER_LABEL)
    return f"/v1/portfolios/{portfolio_id}/orders/{order_number}/calculate-modification"


def _modify_path(portfolio_id: str, order_number: str) -> str:
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    validate_path_segment(order_number, _ORDER_NUMBER_LABEL)
    return f"/v1/portfolios/{portfolio_id}/orders/{order_number}/modify"


def _mod_history_path(portfolio_id: str, order_number: str) -> str:
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    validate_path_segment(order_number, _ORDER_NUMBER_LABEL)
    return f"/v1/portfolios/{portfolio_id}/orders/{order_number}/modification-history"


def _require_two_fa_token(
    two_factor: Optional[TwoFactorClient],
    bearer_token_source: Optional[Callable[[], str]],
) -> str:
    if two_factor is None or bearer_token_source is None:
        raise RuntimeError(_TWO_FA_REQUIRED_MSG)
    return two_factor.acquire_approved_token(bearer_token_source())


async def _require_two_fa_token_async(
    two_factor: Optional[AsyncTwoFactorClient],
    bearer_token_source: Optional[_AsyncTokenSource],
) -> str:
    if two_factor is None or bearer_token_source is None:
        raise RuntimeError(_TWO_FA_REQUIRED_MSG)
    bearer = bearer_token_source()
    if not isinstance(bearer, str):
        bearer = await bearer
    return await two_factor.acquire_approved_token(bearer)


def _serialize_calculation_request(
    request: ModificationCalculationRequest,
) -> dict[str, object]:
    return request.model_dump(by_alias=True, exclude_none=True)


_EXANTE_REQUEST_ID_REQUIRED_MSG = "exanteRequestid is required but missing or empty"


def _serialize_modify_request(request: ModificationRequest) -> dict[str, object]:
    if not request.calculated.exante_request_id:
        raise ValueError(_EXANTE_REQUEST_ID_REQUIRED_MSG)
    return {
        "orderData": request.order_data.model_dump(by_alias=True, exclude_none=True),
        "modificationValues": request.modification_values.model_dump(
            by_alias=True, exclude_none=True
        ),
        "exanteRequestid": request.calculated.exante_request_id,
    }


class OrderModifications:
    """Sync resource for the Order Modifications API endpoints."""

    def __init__(
        self,
        http: HttpTransport,
        two_factor: Optional[TwoFactorClient] = None,
        bearer_token_source: Optional[Callable[[], str]] = None,
    ) -> None:
        self._http = http
        self._two_factor = two_factor
        self._bearer_token_source = bearer_token_source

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
        return self._http.request(
            _GET,
            _mod_properties_path(portfolio_id, order_number),
            response_model=ModificationProperties,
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
        return self._http.request(
            _POST,
            _calc_mod_path(portfolio_id, order_number),
            response_model=CalculatedModificationValuesResponse,
            json_body=_serialize_calculation_request(request),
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
            RuntimeError: When 2FA client or bearer token source is not configured.
        """
        logger.debug("Modifying order %s in portfolio %s", order_number, portfolio_id)
        token_id = _require_two_fa_token(self._two_factor, self._bearer_token_source)
        return self._http.request(
            _POST,
            _modify_path(portfolio_id, order_number),
            response_model=Order,
            json_body=_serialize_modify_request(request),
            headers={_TWO_FA_HEADER: token_id},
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
        return self._http.request(
            _GET,
            _mod_history_path(portfolio_id, order_number),
            response_model=ModificationHistory,
        )


class AsyncOrderModifications:
    """Async resource for the Order Modifications API endpoints."""

    def __init__(
        self,
        http: AsyncHttpTransport,
        two_factor: Optional[AsyncTwoFactorClient] = None,
        bearer_token_source: Optional[_AsyncTokenSource] = None,
    ) -> None:
        self._http = http
        self._two_factor = two_factor
        self._bearer_token_source = bearer_token_source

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
        return await self._http.request(
            _GET,
            _mod_properties_path(portfolio_id, order_number),
            response_model=ModificationProperties,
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
        return await self._http.request(
            _POST,
            _calc_mod_path(portfolio_id, order_number),
            response_model=CalculatedModificationValuesResponse,
            json_body=_serialize_calculation_request(request),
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
            RuntimeError: When 2FA client or bearer token source is not configured.
        """
        logger.debug("Modifying order %s in portfolio %s", order_number, portfolio_id)
        token_id = await _require_two_fa_token_async(
            self._two_factor, self._bearer_token_source
        )
        return await self._http.request(
            _POST,
            _modify_path(portfolio_id, order_number),
            response_model=Order,
            json_body=_serialize_modify_request(request),
            headers={_TWO_FA_HEADER: token_id},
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
        return await self._http.request(
            _GET,
            _mod_history_path(portfolio_id, order_number),
            response_model=ModificationHistory,
        )

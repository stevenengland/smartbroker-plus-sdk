"""Sync-pure request helpers for the Order Modifications resource.

All functions are pure over inputs apart from a debug log: no I/O, no httpx, no await.

See ``_portfolios_requests.py`` for the full pattern-setter conventions
(issue old#77 / PRD old#65).
"""

import logging

from smartbroker_plus_sdk._models._modifications import (
    CalculatedModificationValuesResponse,
    ModificationCalculationRequest,
    ModificationHistory,
    ModificationProperties,
    ModificationRequest,
)
from smartbroker_plus_sdk._models._orders import Order
from smartbroker_plus_sdk._resources._b2b_base import _B2B_BASE_PATH
from smartbroker_plus_sdk._resources._request import ResourceRequest
from smartbroker_plus_sdk._resources._validation import validate_path_segment

logger = logging.getLogger(__name__)

_PORTFOLIO_ID_LABEL = "portfolio_id"
_ORDER_ID_LABEL = "order_id"
_ORDER_NUMBER_LABEL = "order_number"
_EXANTE_REQUEST_ID_REQUIRED_MSG = "exanteRequestid is required but missing or empty"


def modification_properties_path(portfolio_id: str, order_id: str) -> str:
    """Build the URL path for the modification-properties endpoint."""
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    validate_path_segment(order_id, _ORDER_ID_LABEL)
    return (
        f"{_B2B_BASE_PATH}/portfolios/{portfolio_id}/orders/{order_id}"
        "/modification-properties"
    )


def calculate_modification_path(portfolio_id: str, order_id: str) -> str:
    """Build the URL path for the calculate-modification endpoint."""
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    validate_path_segment(order_id, _ORDER_ID_LABEL)
    return (
        f"{_B2B_BASE_PATH}/portfolios/{portfolio_id}/orders/{order_id}"
        "/calculate-modification"
    )


def modify_order_path(portfolio_id: str, order_id: str) -> str:
    """Build the URL path for the modify endpoint."""
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    validate_path_segment(order_id, _ORDER_ID_LABEL)
    return f"{_B2B_BASE_PATH}/portfolios/{portfolio_id}/orders/{order_id}/modify"


def modification_history_path(portfolio_id: str, order_number: str) -> str:
    """Build the URL path for the modification-history endpoint."""
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    validate_path_segment(order_number, _ORDER_NUMBER_LABEL)
    return (
        f"{_B2B_BASE_PATH}/portfolios/{portfolio_id}/orders/{order_number}"
        "/modification-history"
    )


def serialize_calculation_request(
    request: ModificationCalculationRequest,
) -> dict[str, object]:
    """Serialize a ``ModificationCalculationRequest`` to a JSON-safe dict."""
    return request.model_dump(by_alias=True, exclude_none=True)


def serialize_modify_request(request: ModificationRequest) -> dict[str, object]:
    """Serialize a ``ModificationRequest`` to a JSON-safe dict.

    Raises:
        ValueError: When ``exanteRequestid`` is missing or empty.
    """
    if not request.calculated.exante_request_id:
        raise ValueError(_EXANTE_REQUEST_ID_REQUIRED_MSG)
    return {
        "orderData": request.order_data.model_dump(by_alias=True, exclude_none=True),
        "modificationValues": request.modification_values.model_dump(
            by_alias=True, exclude_none=True
        ),
        "exanteRequestid": request.calculated.exante_request_id,
    }


def build_get_modification_properties_request(
    portfolio_id: str,
    order_id: str,
) -> ResourceRequest:
    """Describe ``GET /b2b/api/v1/portfolios/{id}/orders/{orderId}/modification-properties``."""
    return ResourceRequest(
        method="GET",
        path=modification_properties_path(portfolio_id, order_id),
    )


def build_calculate_modification_request(
    portfolio_id: str,
    order_id: str,
    request: ModificationCalculationRequest,
) -> ResourceRequest:
    """Describe ``POST /b2b/api/v1/portfolios/{id}/orders/{orderId}/calculate-modification``."""
    return ResourceRequest(
        method="POST",
        path=calculate_modification_path(portfolio_id, order_id),
        json_body=serialize_calculation_request(request),
    )


def build_modify_order_request(
    portfolio_id: str,
    order_id: str,
    request: ModificationRequest,
) -> ResourceRequest:
    """Describe ``POST /b2b/api/v1/portfolios/{id}/orders/{orderId}/modify``."""
    return ResourceRequest(
        method="POST",
        path=modify_order_path(portfolio_id, order_id),
        json_body=serialize_modify_request(request),
    )


def build_get_modification_history_request(
    portfolio_id: str,
    order_number: str,
) -> ResourceRequest:
    """Describe ``GET /b2b/api/v1/portfolios/{id}/orders/{orderNumber}/modification-history``."""
    return ResourceRequest(
        method="GET",
        path=modification_history_path(portfolio_id, order_number),
    )


def prepare_get_modification_properties(
    portfolio_id: str,
    order_id: str,
) -> tuple[ResourceRequest, type[ModificationProperties]]:
    """Build the modification-properties request and its response model."""
    logger.debug(
        "Getting modification properties for order %s in portfolio %s",
        order_id,
        portfolio_id,
    )
    request = build_get_modification_properties_request(portfolio_id, order_id)
    return request, ModificationProperties


def prepare_calculate_modification(
    portfolio_id: str,
    order_id: str,
    request: ModificationCalculationRequest,
) -> tuple[ResourceRequest, type[CalculatedModificationValuesResponse]]:
    """Build the calculate-modification request and its response model."""
    logger.debug(
        "Calculating modification for order %s in portfolio %s",
        order_id,
        portfolio_id,
    )
    descriptor = build_calculate_modification_request(portfolio_id, order_id, request)
    return descriptor, CalculatedModificationValuesResponse


def prepare_modify_order(
    portfolio_id: str,
    order_id: str,
    request: ModificationRequest,
) -> tuple[ResourceRequest, type[Order]]:
    """Build the modify-order request and its response model.

    Raises:
        ValueError: When ``exanteRequestid`` is missing or empty (propagated
            from ``build_modify_order_request``).
    """
    logger.debug("Modifying order %s in portfolio %s", order_id, portfolio_id)
    descriptor = build_modify_order_request(portfolio_id, order_id, request)
    return descriptor, Order


def prepare_get_modification_history(
    portfolio_id: str,
    order_number: str,
) -> tuple[ResourceRequest, type[ModificationHistory]]:
    """Build the modification-history request and its response model."""
    logger.debug(
        "Getting modification history for order %s in portfolio %s",
        order_number,
        portfolio_id,
    )
    request = build_get_modification_history_request(portfolio_id, order_number)
    return request, ModificationHistory

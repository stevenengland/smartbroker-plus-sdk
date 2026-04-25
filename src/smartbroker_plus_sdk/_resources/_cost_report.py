"""Cost Reports resource — retrieve cost estimation for a portfolio order."""

import logging

from smartbroker_plus_sdk._models._cost_report import CostReport
from smartbroker_plus_sdk._resources._cost_report_requests import (
    build_get_cost_estimation_request,
)
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)

logger = logging.getLogger(__name__)


class CostReports:
    """Sync resource for the Cost Reports API endpoints."""

    def __init__(self, http: HttpTransport) -> None:
        self._http = http

    def get_cost_estimation(
        self,
        portfolio_id: str,
        exante_request_id: str,
    ) -> CostReport:
        """Retrieve the cost report for a previous order calculation.

        Args:
            portfolio_id: The portfolio identifier.
            exante_request_id: The exante request identifier from the order calculation.

        Returns:
            Cost report with order data and cost positions.

        Raises:
            ValueError: When portfolio_id or exante_request_id contains unsafe characters.
        """
        logger.debug(
            "Fetching cost report for portfolio %s, exante_request_id %s",
            portfolio_id,
            exante_request_id,
        )
        req = build_get_cost_estimation_request(portfolio_id, exante_request_id)
        return self._http.request(
            req.method,
            req.path,
            response_model=CostReport,
        )


class AsyncCostReports:
    """Async resource for the Cost Reports API endpoints."""

    def __init__(self, http: AsyncHttpTransport) -> None:
        self._http = http

    async def get_cost_estimation(
        self,
        portfolio_id: str,
        exante_request_id: str,
    ) -> CostReport:
        """Retrieve the cost report for a previous order calculation.

        Args:
            portfolio_id: The portfolio identifier.
            exante_request_id: The exante request identifier from the order calculation.

        Returns:
            Cost report with order data and cost positions.

        Raises:
            ValueError: When portfolio_id or exante_request_id contains unsafe characters.
        """
        logger.debug(
            "Fetching cost report for portfolio %s, exante_request_id %s",
            portfolio_id,
            exante_request_id,
        )
        req = build_get_cost_estimation_request(portfolio_id, exante_request_id)
        return await self._http.request(
            req.method,
            req.path,
            response_model=CostReport,
        )

"""Tradeability resource — check instrument tradeability for a portfolio."""

import logging
from typing import Optional

from smartbroker_plus_api._models._common import ApiVersion
from smartbroker_plus_api._models._tradeability import Tradeability as _Tradeability
from smartbroker_plus_api._resources._tradeability_requests import (
    build_check_tradeability_request,
)
from smartbroker_plus_api._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)

logger = logging.getLogger(__name__)


class Tradeability:
    """Sync resource for the Tradeability API endpoints."""

    def __init__(
        self,
        http: HttpTransport,
        api_version: ApiVersion = ApiVersion.V2,
    ) -> None:
        self._http = http
        self._api_version = api_version

    def check_tradeability(
        self,
        portfolio_id: str,
        isin: str,
        check_portfolio: Optional[bool] = None,
        account_id: Optional[str] = None,
        api_version: Optional[ApiVersion] = None,
    ) -> _Tradeability:
        """Check instrument tradeability.

        Args:
            portfolio_id: The portfolio identifier.
            isin: The instrument ISIN to check.
            check_portfolio: If True, existing portfolio assets are taken into
                account when determining available sell order models.
            account_id: Optional account ID to scope the check (V2 only).
            api_version: Override the resource-level API version.

        Returns:
            Tradeability result with buy/sell exchange and model details.

        Raises:
            ValueError: When account_id is provided with V1.
        """
        logger.debug(
            "Checking tradeability for ISIN %s in portfolio %s", isin, portfolio_id
        )
        req = build_check_tradeability_request(
            portfolio_id,
            isin,
            api_version=api_version or self._api_version,
            check_portfolio=check_portfolio,
            account_id=account_id,
        )
        return self._http.request(
            req.method,
            req.path,
            response_model=_Tradeability,
            query_params=req.query_params,
        )


class AsyncTradeability:
    """Async resource for the Tradeability API endpoints."""

    def __init__(
        self,
        http: AsyncHttpTransport,
        api_version: ApiVersion = ApiVersion.V2,
    ) -> None:
        self._http = http
        self._api_version = api_version

    async def check_tradeability(
        self,
        portfolio_id: str,
        isin: str,
        check_portfolio: Optional[bool] = None,
        account_id: Optional[str] = None,
        api_version: Optional[ApiVersion] = None,
    ) -> _Tradeability:
        """Check instrument tradeability.

        Args:
            portfolio_id: The portfolio identifier.
            isin: The instrument ISIN to check.
            check_portfolio: If True, existing portfolio assets are taken into
                account when determining available sell order models.
            account_id: Optional account ID to scope the check (V2 only).
            api_version: Override the resource-level API version.

        Returns:
            Tradeability result with buy/sell exchange and model details.

        Raises:
            ValueError: When account_id is provided with V1.
        """
        logger.debug(
            "Checking tradeability for ISIN %s in portfolio %s", isin, portfolio_id
        )
        req = build_check_tradeability_request(
            portfolio_id,
            isin,
            api_version=api_version or self._api_version,
            check_portfolio=check_portfolio,
            account_id=account_id,
        )
        return await self._http.request(
            req.method,
            req.path,
            response_model=_Tradeability,
            query_params=req.query_params,
        )

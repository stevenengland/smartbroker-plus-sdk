"""Tradeability resource — check instrument tradeability for a portfolio."""

import logging
from typing import Optional

from smartbroker_plus_api._models._common import ApiVersion
from smartbroker_plus_api._models._tradeability import Tradeability as _Tradeability
from smartbroker_plus_api._resources._validation import validate_path_segment
from smartbroker_plus_api._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)

logger = logging.getLogger(__name__)

_GET = "GET"


def _tradeability_path(
    portfolio_id: str,
    isin: str,
    version: ApiVersion,
    account_id: Optional[str] = None,
) -> str:
    validate_path_segment(portfolio_id, "portfolio_id")
    validate_path_segment(isin, "isin")
    if version == ApiVersion.V1:
        return f"/v1/portfolios/{portfolio_id}/orders/tradeability"
    if account_id is not None:
        validate_path_segment(account_id, "account_id")
        return (
            f"/v2/portfolios/{portfolio_id}"
            f"/account/{account_id}/tradeability/{isin}"
        )
    return f"/v2/portfolios/{portfolio_id}/tradeability/{isin}"


def _tradeability_params(
    isin: str,
    version: ApiVersion,
    check_portfolio: Optional[bool],
) -> Optional[dict[str, str]]:
    query: dict[str, str] = {}
    if version == ApiVersion.V1:
        query["isin"] = isin
    if check_portfolio is not None:
        query["checkPortfolio"] = str(check_portfolio).lower()
    return query or None


def _resolve_version(
    per_call: Optional[ApiVersion],
    resource_default: ApiVersion,
) -> ApiVersion:
    if per_call is not None:
        return per_call
    return resource_default


def _validate_account_version(
    account_id: Optional[str],
    version: ApiVersion,
) -> None:
    if account_id is not None and version == ApiVersion.V1:
        raise ValueError(
            "Account-scoped tradeability is not available in V1",
        )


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
        version = _resolve_version(api_version, self._api_version)
        _validate_account_version(account_id, version)
        return self._http.request(
            _GET,
            _tradeability_path(portfolio_id, isin, version, account_id),
            response_model=_Tradeability,
            query_params=_tradeability_params(isin, version, check_portfolio),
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
        version = _resolve_version(api_version, self._api_version)
        _validate_account_version(account_id, version)
        return await self._http.request(
            _GET,
            _tradeability_path(portfolio_id, isin, version, account_id),
            response_model=_Tradeability,
            query_params=_tradeability_params(isin, version, check_portfolio),
        )

"""Tradeability resource — check instrument tradeability for a portfolio."""

from typing import Optional

from smartbroker_plus_api.models.tradeability import Tradeability as _Tradeability
from smartbroker_plus_api.transport.http_client import AsyncHttpClient, HttpClient

_GET = "GET"


def _v2_path(portfolio_id: str, isin: str) -> str:
    return f"/v2/portfolios/{portfolio_id}/tradeability/{isin}"


def _v2_account_path(portfolio_id: str, account_number: str, isin: str) -> str:
    return f"/v2/portfolios/{portfolio_id}/account/{account_number}/tradeability/{isin}"


def _v1_path(portfolio_id: str) -> str:
    return f"/v1/portfolios/{portfolio_id}/orders/tradeability"


def _check_portfolio_params(
    check_portfolio: Optional[bool],
) -> Optional[dict[str, str]]:
    if check_portfolio is None:
        return None
    return {"checkPortfolio": str(check_portfolio).lower()}


class Tradeability:
    """Sync resource for the Tradeability API endpoints."""

    def __init__(self, http: HttpClient) -> None:
        self._http = http

    def check_tradeability(
        self,
        portfolio_id: str,
        isin: str,
        check_portfolio: Optional[bool] = None,
    ) -> _Tradeability:
        """Check instrument tradeability using the V2 endpoint.

        Args:
            portfolio_id: The portfolio identifier.
            isin: The instrument ISIN to check.
            check_portfolio: If True, existing portfolio assets are taken into
                account when determining available sell order models.

        Returns:
            Tradeability result with buy/sell exchange and model details.
        """
        return self._http.request(
            _GET,
            _v2_path(portfolio_id, isin),
            response_model=_Tradeability,
            query_params=_check_portfolio_params(check_portfolio),
        )

    def check_tradeability_with_account(
        self,
        portfolio_id: str,
        isin: str,
        account_number: str,
        check_portfolio: Optional[bool] = None,
    ) -> _Tradeability:
        """Check instrument tradeability scoped to a specific account (V2).

        Args:
            portfolio_id: The portfolio identifier.
            isin: The instrument ISIN to check.
            account_number: The account number to scope the check to.
            check_portfolio: If True, existing portfolio assets are taken into
                account when determining available sell order models.

        Returns:
            Tradeability result with buy/sell exchange and model details.
        """
        return self._http.request(
            _GET,
            _v2_account_path(portfolio_id, account_number, isin),
            response_model=_Tradeability,
            query_params=_check_portfolio_params(check_portfolio),
        )

    def check_tradeability_v1(
        self,
        portfolio_id: str,
        isin: str,
    ) -> _Tradeability:
        """Check instrument tradeability using the V1 fallback endpoint.

        Args:
            portfolio_id: The portfolio identifier.
            isin: The instrument ISIN to check (passed as query parameter).

        Returns:
            Tradeability result with buy/sell exchange and model details.
        """
        return self._http.request(
            _GET,
            _v1_path(portfolio_id),
            response_model=_Tradeability,
            query_params={"isin": isin},
        )


class AsyncTradeability:
    """Async resource for the Tradeability API endpoints."""

    def __init__(self, http: AsyncHttpClient) -> None:
        self._http = http

    async def check_tradeability(
        self,
        portfolio_id: str,
        isin: str,
        check_portfolio: Optional[bool] = None,
    ) -> _Tradeability:
        """Check instrument tradeability using the V2 endpoint.

        Args:
            portfolio_id: The portfolio identifier.
            isin: The instrument ISIN to check.
            check_portfolio: If True, existing portfolio assets are taken into
                account when determining available sell order models.

        Returns:
            Tradeability result with buy/sell exchange and model details.
        """
        return await self._http.request(
            _GET,
            _v2_path(portfolio_id, isin),
            response_model=_Tradeability,
            query_params=_check_portfolio_params(check_portfolio),
        )

    async def check_tradeability_with_account(
        self,
        portfolio_id: str,
        isin: str,
        account_number: str,
        check_portfolio: Optional[bool] = None,
    ) -> _Tradeability:
        """Check instrument tradeability scoped to a specific account (V2).

        Args:
            portfolio_id: The portfolio identifier.
            isin: The instrument ISIN to check.
            account_number: The account number to scope the check to.
            check_portfolio: If True, existing portfolio assets are taken into
                account when determining available sell order models.

        Returns:
            Tradeability result with buy/sell exchange and model details.
        """
        return await self._http.request(
            _GET,
            _v2_account_path(portfolio_id, account_number, isin),
            response_model=_Tradeability,
            query_params=_check_portfolio_params(check_portfolio),
        )

    async def check_tradeability_v1(
        self,
        portfolio_id: str,
        isin: str,
    ) -> _Tradeability:
        """Check instrument tradeability using the V1 fallback endpoint.

        Args:
            portfolio_id: The portfolio identifier.
            isin: The instrument ISIN to check (passed as query parameter).

        Returns:
            Tradeability result with buy/sell exchange and model details.
        """
        return await self._http.request(
            _GET,
            _v1_path(portfolio_id),
            response_model=_Tradeability,
            query_params={"isin": isin},
        )

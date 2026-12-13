"""Sync-pure request helpers for the Tradeability resource.

All functions are pure over inputs apart from a debug log: no I/O, no httpx, no await. Path-segment
validation and the V1/account-id combo check run here so invalid input
fails fast without touching the transport.

See ``_portfolios_requests.py`` for the full pattern-setter conventions
(issue old#77 / PRD old#65).
"""

import logging
from typing import Optional

from smartbroker_plus_sdk._models._common import ApiVersion
from smartbroker_plus_sdk._models._tradeability import Tradeability
from smartbroker_plus_sdk._resources._b2b_base import _B2B_BASE_PATH, _B2B_V2_BASE_PATH
from smartbroker_plus_sdk._resources._request import ResourceRequest
from smartbroker_plus_sdk._resources._validation import validate_path_segment

logger = logging.getLogger(__name__)


def _tradeability_path(
    portfolio_id: str,
    isin: str,
    version: ApiVersion,
    account_id: Optional[str],
) -> str:
    validate_path_segment(portfolio_id, "portfolio_id")
    validate_path_segment(isin, "isin")
    if version == ApiVersion.V1:
        return f"{_B2B_BASE_PATH}/portfolios/{portfolio_id}/orders/tradeability"
    if account_id is not None:
        validate_path_segment(account_id, "account_id")
        return (
            f"{_B2B_V2_BASE_PATH}/portfolios/{portfolio_id}"
            f"/account/{account_id}/tradeability/{isin}"
        )
    return f"{_B2B_V2_BASE_PATH}/portfolios/{portfolio_id}/tradeability/{isin}"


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


def _validate_account_version(
    account_id: Optional[str],
    version: ApiVersion,
) -> None:
    if account_id is not None and version == ApiVersion.V1:
        raise ValueError(
            "Account-scoped tradeability is not available in V1",
        )


def build_check_tradeability_request(
    portfolio_id: str,
    isin: str,
    *,
    api_version: ApiVersion,
    check_portfolio: Optional[bool] = None,
    account_id: Optional[str] = None,
) -> ResourceRequest:
    """Describe the tradeability-check request for V1 or V2.

    Args:
        portfolio_id: The portfolio identifier.
        isin: The instrument ISIN to check.
        api_version: Resolved API version (V1 or V2) to target.
        check_portfolio: If True, existing portfolio assets are taken into
            account when determining available sell order models.
        account_id: Optional account ID to scope the check (V2 only).

    Returns:
        The frozen request descriptor.

    Raises:
        ValueError: If ``account_id`` is provided with V1, or if any
            path segment contains disallowed characters.
    """
    _validate_account_version(account_id, api_version)
    return ResourceRequest(
        method="GET",
        path=_tradeability_path(portfolio_id, isin, api_version, account_id),
        query_params=_tradeability_params(isin, api_version, check_portfolio),
    )


def prepare_check_tradeability(
    portfolio_id: str,
    isin: str,
    *,
    api_version: ApiVersion,
    check_portfolio: Optional[bool] = None,
    account_id: Optional[str] = None,
) -> tuple[ResourceRequest, type[Tradeability]]:
    """Prepare the ``tradeability.check_tradeability`` request.

    Pure over inputs apart from a debug log. The V1/V2 routing lives in
    ``build_check_tradeability_request``; the response model is
    ``Tradeability`` for both versions.

    Raises:
        ValueError: If ``account_id`` is provided with V1, or if any
            path segment contains disallowed characters.
    """
    logger.debug(
        "Checking tradeability for ISIN %s in portfolio %s", isin, portfolio_id
    )
    return (
        build_check_tradeability_request(
            portfolio_id,
            isin,
            api_version=api_version,
            check_portfolio=check_portfolio,
            account_id=account_id,
        ),
        Tradeability,
    )

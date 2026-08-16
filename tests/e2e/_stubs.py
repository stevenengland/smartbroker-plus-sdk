"""WireMock stub-mapping helpers for Smartbroker+ E2E tests.

Each helper is a plain function that POSTs a single mapping definition
to the WireMock admin API on a running container. One helper per request
shape — keep them small and explicit so a new e2e test can compose its
own scenario without inheriting unrelated stubs.

Mappings are reset between tests by the ``wiremock_base_url`` fixture
in ``tests/e2e/conftest.py``; helpers do not need to clean up.
"""

from __future__ import annotations

from typing import Optional

import httpx

from tests._order_fixtures import (  # private-import-allow: test-suite-internal helper
    depot_booking_json,
)

OrderPage = list[dict[str, object]]

_PORTFOLIO_ID = "8904485001"
_POSITION_ISIN = "US67066G1040"
_ORDER_ID = 7588880
_DEPOT_BOOKING_ORDER_ID = 7588881
_EXANTE_REQUEST_ID = "req-e2e-001"
_TRADEABILITY_ISIN = "DE0007100000"
_TRANSACTION_ID = "txn-e2e-001"
_MODIFICATION_HISTORY_ENTRY_ID = 1001


def _fake_order() -> dict[str, object]:
    """Return the one order body every order stub answers with.

    The list, by-number and by-internal-id endpoints all describe the same
    order; only the envelope around it differs, so the body lives here once.
    """
    return {
        "id": _ORDER_ID,
        "number": str(_ORDER_ID),
        "isin": _POSITION_ISIN,
        "assetName": "NVIDIA Corp.",
        "assetQuotation": "UNIT",
        "instrumentType": "SHARE",
        "direction": "BUY",
        "exchange": "NAD",
        "units": 1.0,
        "model": "MARKET",
        "status": "OPEN",
        "validityType": "GOOD_FOR_THE_DAY",
        "isCancellable": True,
        "isModifiable": False,
        "creationDateTime": "2024-01-01T10:00:00",
        "tradeCurrency": "EUR",
    }


def _depot_booking_order() -> dict[str, object]:
    """Return a depot-booking record as production files it."""
    return depot_booking_json(id=_DEPOT_BOOKING_ORDER_ID, isin=_POSITION_ISIN)


def orders_page_with_depot_booking() -> OrderPage:
    """Return an order page mixing the fake trade with a depot booking."""
    return [_fake_order(), _depot_booking_order()]


def stub_portfolios(base_url: str) -> None:
    """Register GET /b2b/api/v1/portfolios with a single fake portfolio."""
    mapping = {
        "request": {"method": "GET", "urlPath": "/b2b/api/v1/portfolios"},
        "response": {
            "status": 200,
            "headers": {"Content-Type": "application/json"},
            "jsonBody": [
                {
                    "id": _PORTFOLIO_ID,
                    "firstName": "Max",
                    "lastName": "Mustermann",
                    "portfolioName": "Test Depot",
                    "currency": "EUR",
                    "portfolioType": "TRADING",
                    "tradingAllowed": True,
                    "accounts": [],
                    "cryptoAccounts": [],
                    "securityAccounts": [],
                }
            ],
        },
    }
    httpx.post(f"{base_url}/__admin/mappings", json=mapping, timeout=5.0)


def stub_positions(base_url: str, portfolio_id: str) -> None:
    """Register GET /b2b/api/v1/portfolios/{id}/positions with a single fake position."""
    # Bruno collection entry: Get Positions.bru
    mapping = {
        "request": {
            "method": "GET",
            "urlPathPattern": f"/b2b/api/v1/portfolios/{portfolio_id}/positions",
        },
        "response": {
            "status": 200,
            "headers": {"Content-Type": "application/json"},
            "jsonBody": {
                "items": [
                    {
                        "isin": _POSITION_ISIN,
                        "assetName": "NVIDIA Corp.",
                        "assetQuotation": "UNIT",
                        "instrumentType": "SHARE",
                        "custodyCountry": "DE",
                        "currency": "USD",
                        "units": 10.0,
                    }
                ],
                "size": 1,
                "total": 1,
            },
        },
    }
    httpx.post(f"{base_url}/__admin/mappings", json=mapping, timeout=5.0)


def stub_invalid_grant_on_refresh(base_url: str) -> None:
    """Register POST /protocol/openid-connect/token with an invalid_grant error.

    Mirrors a Keycloak refresh-token rejection. The CLI maps this to
    ``SessionInvalidError``, which the auto-relogin retry path then
    handles (or, in non-TTY mode, surfaces as an authentication exit).
    """
    mapping = {
        "request": {
            "method": "POST",
            "urlPath": "/protocol/openid-connect/token",
        },
        "response": {
            "status": 400,
            "headers": {"Content-Type": "application/json"},
            "jsonBody": {
                "error": "invalid_grant",
                "error_description": "Refresh token expired",
            },
        },
    }
    httpx.post(f"{base_url}/__admin/mappings", json=mapping, timeout=5.0)


def stub_calculate_basic_order(base_url: str) -> None:
    """Register POST /b2b/api/v1/portfolios/{id}/orders/calculate/basic with a fake response."""
    mapping = {
        "request": {
            "method": "POST",
            "urlPathPattern": f"/b2b/api/v1/portfolios/{_PORTFOLIO_ID}/orders/calculate/basic",
        },
        "response": {
            "status": 200,
            "headers": {"Content-Type": "application/json"},
            "jsonBody": {
                "orderData": {
                    "orderType": "MARKET",
                    "buyingPower": "10000.00",
                    "isin": "US67066G1040",
                    "securityIdentifier": "US67066G1040",
                    "depotNumber": "1234567",
                    "accountNumberForPayment": "DE0012345678",
                    "exchange": "NAD",
                    "transactionDirection": "BUY",
                    "exanteRequestid": "req-e2e-001",
                    "validity": "GOOD_FOR_THE_DAY",
                    "quotation": "UNIT",
                    "custodyCountry": "DE",
                    "tradeCurrency": "EUR",
                    "numbers": 1.0,
                    "totalFee": "5.90",
                    "tradeAmount": "195.00",
                },
                "fees": [],
            },
        },
    }
    httpx.post(f"{base_url}/__admin/mappings", json=mapping, timeout=5.0)


def stub_orders_list_all(
    base_url: str,
    portfolio_id: str,
    items: Optional[OrderPage] = None,
) -> None:
    """Register GET /b2b/api/v1/portfolios/{id}/orders/all with a page of orders.

    Defaults to the single fake order every existing scenario expects; pass
    ``items`` to answer a different page, such as one mixing a trade with a
    depot booking.
    """
    # Bruno collection entry: Get All Open Orders.bru
    records = items
    if records is None:
        records = [_fake_order()]
    mapping = {
        "request": {
            "method": "GET",
            "urlPathPattern": f"/b2b/api/v1/portfolios/{portfolio_id}/orders/all",
        },
        "response": {
            "status": 200,
            "headers": {"Content-Type": "application/json"},
            "jsonBody": {
                "items": records,
                "size": len(records),
                "total": len(records),
            },
        },
    }
    httpx.post(f"{base_url}/__admin/mappings", json=mapping, timeout=5.0)


def stub_order_get(base_url: str, portfolio_id: str, order_number: str) -> None:
    """Register GET /b2b/api/v1/portfolios/{id}/orders/{num} with a single fake order.

    Mirrors the dedicated single-order endpoint that ``orders get`` calls
    via ``client.orders.get()``. The response carries the same ``Orders``
    wrapper shape as ``stub_orders_list_all`` — ``orders.get()`` returns an
    ``Orders`` model regardless of how many entries the order resolves to.
    """
    mapping = {
        "request": {
            "method": "GET",
            "urlPathPattern": (
                f"/b2b/api/v1/portfolios/{portfolio_id}/orders/{order_number}"
            ),
        },
        "response": {
            "status": 200,
            "headers": {"Content-Type": "application/json"},
            "jsonBody": {
                "items": [_fake_order()],
                "size": 1,
            },
        },
    }
    httpx.post(f"{base_url}/__admin/mappings", json=mapping, timeout=5.0)


def stub_order_get_by_internal_id(
    base_url: str, portfolio_id: str, internal_id: int
) -> None:
    """Register GET /b2b/api/v1/portfolios/{id}/orders/byid/{internalId}.

    Unlike the by-number endpoint, this one answers with a bare order
    object — no ``items``/``size`` wrapper — as the captured sandbox
    response records.
    """
    mapping = {
        "request": {
            "method": "GET",
            "urlPathPattern": (
                f"/b2b/api/v1/portfolios/{portfolio_id}/orders/byid/{internal_id}"
            ),
        },
        "response": {
            "status": 200,
            "headers": {"Content-Type": "application/json"},
            "jsonBody": _fake_order(),
        },
    }
    httpx.post(f"{base_url}/__admin/mappings", json=mapping, timeout=5.0)


def stub_cost_report(base_url: str, portfolio_id: str) -> None:
    """Register GET /b2b/api/v1/portfolios/{id}/orders/costreport/{exante_id} with a fake cost report."""
    # Bruno collection entry: Get Costreport.bru
    mapping = {
        "request": {
            "method": "GET",
            "urlPathPattern": (
                f"/b2b/api/v1/portfolios/{portfolio_id}/orders/costreport/{_EXANTE_REQUEST_ID}"
            ),
        },
        "response": {
            "status": 200,
            "headers": {"Content-Type": "application/json"},
            "jsonBody": {
                "orderData": {
                    "isin": _POSITION_ISIN,
                    "exchange": "NAD",
                    "numbers": "1.0",
                    "price": "195.00",
                    "tradeCurrency": "EUR",
                },
                "costsData": [
                    {
                        "positionType": "SUM_ALLCOSTS",
                        "amount": "5.90",
                        "percentage": "3.02",
                    }
                ],
                "costsOnReturnData": [],
            },
        },
    }
    httpx.post(f"{base_url}/__admin/mappings", json=mapping, timeout=5.0)


def stub_check_tradeability(base_url: str, portfolio_id: str) -> None:
    """Register GET /b2b/api/v2/portfolios/{id}/tradeability/{isin} with a fake tradeability result."""
    # Bruno collection entry: v2 Check Tradeability.bru
    mapping = {
        "request": {
            "method": "GET",
            "urlPathPattern": (
                f"/b2b/api/v2/portfolios/{portfolio_id}/tradeability/{_TRADEABILITY_ISIN}"
            ),
        },
        "response": {
            "status": 200,
            "headers": {"Content-Type": "application/json"},
            "jsonBody": {
                "tradeable": True,
                "buy": {
                    "authorized": True,
                    "tradeable": True,
                    "assetDetails": {
                        "name": "Mercedes-Benz Group AG",
                        "isin": _TRADEABILITY_ISIN,
                        "quotation": "UNIT",
                        "instrumentType": "SHARE",
                        "isPriipNecessary": False,
                        "isKidAvailable": True,
                    },
                    "exchanges": [
                        {
                            "shortCode": "XET",
                            "displayName": "Xetra",
                            "currencyShortCode": "EUR",
                            "models": ["MARKET", "LIMIT"],
                            "validityTypes": ["GOOD_FOR_THE_DAY"],
                        }
                    ],
                    "riskHints": [],
                    "authorizedReasons": [],
                    "tradeableReasons": [],
                },
                "sell": {
                    "authorized": True,
                    "tradeable": True,
                    "exchanges": [],
                    "riskHints": [],
                    "authorizedReasons": [],
                    "tradeableReasons": [],
                },
            },
        },
    }
    httpx.post(f"{base_url}/__admin/mappings", json=mapping, timeout=5.0)


def stub_list_pending_transactions(base_url: str) -> None:
    """Register GET /transaction-service/api/v1/transactions/me with fake transactions."""
    # Bruno collection entry: 2FA_Auth/Get Pending Transactions.bru
    mapping = {
        "request": {
            "method": "GET",
            "urlPath": "/transaction-service/api/v1/transactions/me",
        },
        "response": {
            "status": 200,
            "headers": {"Content-Type": "application/json"},
            "jsonBody": [
                {
                    "id": _TRANSACTION_ID,
                    "profileId": "profile-e2e-001",
                    "title": "Test Transaction",
                    "calculatedTan": "123456",
                    "details": [],
                    "status": "PENDING",
                    "mode": "VERIFICATION_CODE",
                    "createdAt": "2024-01-01T10:00:00",
                }
            ],
        },
    }
    httpx.post(f"{base_url}/__admin/mappings", json=mapping, timeout=5.0)


def stub_modification_properties(
    base_url: str, portfolio_id: str, order_id: str
) -> None:
    """Register GET /b2b/api/v1/portfolios/{id}/orders/{orderId}/modification-properties."""
    # No Bruno entry — shaped from Swagger and _models/_modifications.py
    mapping = {
        "request": {
            "method": "GET",
            "urlPathPattern": (
                f"/b2b/api/v1/portfolios/{portfolio_id}/orders/{order_id}"
                "/modification-properties"
            ),
        },
        "response": {
            "status": 200,
            "headers": {"Content-Type": "application/json"},
            "jsonBody": {
                "orderData": {
                    "id": _ORDER_ID,
                    "number": str(_ORDER_ID),
                    "isin": _POSITION_ISIN,
                    "assetName": "NVIDIA Corp.",
                    "assetQuotation": "UNIT",
                    "instrumentType": "SHARE",
                    "direction": "BUY",
                    "exchange": "NAD",
                    "units": 1.0,
                    "model": "MARKET",
                    "status": "OPEN",
                    "validityType": "GOOD_FOR_THE_DAY",
                    "isCancellable": True,
                    "isModifiable": True,
                    "creationDateTime": "2024-01-01T10:00:00",
                    "tradeCurrency": "EUR",
                },
                "currentValues": {"model": "MARKET"},
                "capabilities": {
                    "canChangeModel": False,
                    "canChangeLimit": True,
                    "canChangeStopLimit": False,
                    "canChangeTrailingStop": False,
                    "canChangeValidityDateTime": False,
                    "allowedOrderModels": [],
                    "allowedValidityTypes": [],
                    "allowedTrailingStopTypes": [],
                },
            },
        },
    }
    httpx.post(f"{base_url}/__admin/mappings", json=mapping, timeout=5.0)


def stub_modification_history(
    base_url: str, portfolio_id: str, order_number: str
) -> None:
    """Register GET /b2b/api/v1/portfolios/{id}/orders/{num}/modification-history."""
    # No Bruno entry — shaped from Swagger and _models/_modifications.py
    mapping = {
        "request": {
            "method": "GET",
            "urlPathPattern": (
                f"/b2b/api/v1/portfolios/{portfolio_id}/orders/{order_number}"
                "/modification-history"
            ),
        },
        "response": {
            "status": 200,
            "headers": {"Content-Type": "application/json"},
            "jsonBody": {
                "orderData": {
                    "id": _ORDER_ID,
                    "number": str(_ORDER_ID),
                    "isin": _POSITION_ISIN,
                    "assetName": "NVIDIA Corp.",
                    "assetQuotation": "UNIT",
                    "instrumentType": "SHARE",
                    "direction": "BUY",
                    "exchange": "NAD",
                    "units": 1.0,
                    "model": "MARKET",
                    "status": "OPEN",
                    "validityType": "GOOD_FOR_THE_DAY",
                    "isCancellable": True,
                    "isModifiable": True,
                    "creationDateTime": "2024-01-01T10:00:00",
                    "tradeCurrency": "EUR",
                },
                "modificationHistory": [
                    {
                        "id": _MODIFICATION_HISTORY_ENTRY_ID,
                        "requestNumber": "req-mod-001",
                        "createdOn": "2024-01-01T10:00:00",
                        "modifiedOn": "2024-01-01T10:05:00",
                        "status": "OPEN",
                    }
                ],
            },
        },
    }
    httpx.post(f"{base_url}/__admin/mappings", json=mapping, timeout=5.0)

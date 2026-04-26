"""WireMock stub-mapping helpers for Smartbroker+ E2E tests."""

from __future__ import annotations

import httpx

_PORTFOLIO_ID = "8904485001"


def stub_portfolios(base_url: str) -> None:
    """Register GET /v1/portfolios with a single fake portfolio."""
    mapping = {
        "request": {"method": "GET", "urlPath": "/v1/portfolios"},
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


def stub_calculate_basic_order(base_url: str) -> None:
    """Register POST /v1/portfolios/{id}/orders/calculate/basic with a fake response."""
    mapping = {
        "request": {
            "method": "POST",
            "urlPathPattern": f"/v1/portfolios/{_PORTFOLIO_ID}/orders/calculate/basic",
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

"""One builder per vendor wire shape the fake network serves.

Every body is in the vendor's camelCase wire form and is what the SDK and the
CLI tests hand :class:`tests._fake_broker.FakeBroker` to answer with. Keyword
overrides replace individual keys, so a test states only what it depends on;
a key the model does not declare is rejected rather than added, because a
misspelling would otherwise pass silently as a field pydantic ignores. The
depot-booking shape lives in ``tests/_order_fixtures.py``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from pydantic import BaseModel

from smartbroker_plus_sdk import (
    CalculatedOrder,
    CalculatedRealtimeOrder,
    CustomerProfileAccountNumbers,
    Order,
    Portfolio,
)

JsonObject = dict[str, object]


def _with_overrides(
    model: type[BaseModel],
    body: JsonObject,
    overrides: Mapping[str, object],
) -> JsonObject:
    known = {field.alias or name for name, field in model.model_fields.items()}
    unknown = overrides.keys() - known
    if unknown:
        raise TypeError(f"unknown {model.__name__} keys: {sorted(unknown)}")
    return {**body, **overrides}


def portfolio_json(**overrides: object) -> JsonObject:
    """One portfolio, as ``GET /portfolios`` lists it.

    Args:
        **overrides: Wire keys to replace or add.

    Returns:
        The portfolio body.
    """
    body: JsonObject = {
        "id": "PF001",
        "firstName": "Max",
        "lastName": "Mustermann",
        "portfolioName": "Test Portfolio",
        "currency": "EUR",
        "portfolioType": "TRADING",
        "tradingAllowed": True,
        "accounts": [],
        "securityAccounts": [],
        "cryptoAccounts": [],
        "value": None,
        "totalBuyingPower": None,
        "absChange": None,
        "relChange": None,
        "absChangeDay": None,
        "relChangeDay": None,
    }
    return _with_overrides(Portfolio, body, overrides)


def account_numbers_json(**overrides: object) -> JsonObject:
    """The caller's account numbers, as ``GET /profiles/me/account-numbers`` answers.

    Args:
        **overrides: Wire keys to replace.

    Returns:
        The account-numbers body.
    """
    body: JsonObject = {
        "accountNumber": "ACC-001",
        "custodyAccountNumber": "CUS-001",
        "customerNumber": "CU-999",
    }
    return _with_overrides(CustomerProfileAccountNumbers, body, overrides)


def order_json(**overrides: object) -> JsonObject:
    """One open market order, as the order listings and ``GET`` return it.

    Args:
        **overrides: Wire keys to replace or add, e.g. ``id=7`` or
            ``status="EXECUTED"``.

    Returns:
        The order body.
    """
    body: JsonObject = {
        "id": 1,
        "number": "ORD0001",
        "isin": "DE0001234567",  # pragma: allowlist secret
        "assetName": "Test Asset",
        "assetQuotation": "UNIT",
        "instrumentType": "SHARE",
        "direction": "BUY",
        "exchange": "XETRA",
        "units": 10.0,
        "model": "MARKET",
        "status": "OPEN",
        "validityType": "GOOD_FOR_THE_DAY",
        "isCancellable": True,
        "isModifiable": True,
        "creationDateTime": "2024-01-01T10:00:00Z",
        "tradeCurrency": "EUR",
    }
    return _with_overrides(Order, body, overrides)


def calculated_order_json(**overrides: object) -> JsonObject:
    """The ``orderData`` of a basic calculate response: one priced BUY.

    Args:
        **overrides: Wire keys to replace or add.

    Returns:
        The calculated-order body.
    """
    body: JsonObject = {
        "orderType": "MARKET",
        "buyingPower": "10000.00",
        "isin": "US67066G1040",
        "securityIdentifier": "SEC-1",
        "depotNumber": "D-1",
        "accountNumberForPayment": "ACC-1",
        "exchange": "NAD",
        "transactionDirection": "BUY",
        "exanteRequestid": "req-abc",
        "validity": "GOOD_FOR_THE_DAY",
        "quotation": "UNIT",
        "custodyCountry": "DE",
        "tradeCurrency": "EUR",
        "numbers": 1.0,
    }
    return _with_overrides(CalculatedOrder, body, overrides)


def calculation_json(
    *,
    fees: Iterable[JsonObject] = (),
    **order_data: object,
) -> JsonObject:
    """A basic calculate response, as ``POST …/orders/calculate/basic`` answers.

    Args:
        fees: The fee lines.
        **order_data: Overrides for :func:`calculated_order_json`.

    Returns:
        The calculation body.
    """
    return {"orderData": calculated_order_json(**order_data), "fees": list(fees)}


def realtime_calculation_json(
    *,
    fees: Iterable[JsonObject] = (),
    **order_data: object,
) -> JsonObject:
    """A realtime calculate response, as ``POST …/calculate/realtime`` answers.

    Args:
        fees: The fee lines.
        **order_data: Wire keys of the ``orderData`` to replace or add.

    Returns:
        The realtime calculation body.
    """
    body: JsonObject = {
        "depotNumber": "D-1",
        "accountNumberForPayment": "ACC-1",
        "transactionDirection": "BUY",
        "isin": "US67066G1040",
        "securityIdentifier": "SEC-1",
        "custodyCountry": "DE",
        "exchange": "NAD",
        "tradeCurrency": "EUR",
        "exanteRequestid": "req-rt",
        "buyingPower": "10000.00",
        "transactionNumber": "TXN-1",
        "numbers": 5.0,
        "realtimePrice": 135.5,
        "quotation": "UNIT",
    }
    return {
        "orderData": _with_overrides(CalculatedRealtimeOrder, body, order_data),
        "fees": list(fees),
    }


def problem_body(message_key: str, status: int) -> JsonObject:
    """An RFC 9457 problem body carrying a vendor ``messageKey``.

    Args:
        message_key: The vendor key, under ``properties.messageKey``.
        status: The status the body reports; send it with the same status.

    Returns:
        The problem body.
    """
    return {
        "type": "about:blank",
        "title": "Problem",
        "status": status,
        "detail": f"{message_key} raised by the test server.",
        "properties": {"messageKey": message_key},
    }

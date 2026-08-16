"""Shared wire-shape builders for the depot-booking order test suites.

A single definition of the depot-booking wire shape, consumed by the model,
resource, CLI and E2E tests so a vendor-shape change touches one file instead
of five.

A depot booking is a custody movement the vendor files into the order
collection. Such a record never reached a venue, so it carries no
``exchange`` — the key is absent rather than null — and no ``limit`` or
``validityDateTime``. Swagger nonetheless declares ``exchange`` required;
see #733.
"""

from __future__ import annotations

from smartbroker_plus_sdk.trading import Order

BOOKING_ID = 7588881
BOOKING_NUMBER = "BOOK-001"
BOOKING_ISIN = "US67066G1040"


def depot_booking_json(**overrides: object) -> dict[str, object]:
    """Return a depot-booking record in vendor (camelCase) wire form.

    Keyword overrides replace individual keys, so a suite that needs its own
    id or isin states only that difference. A keyword the body does not define
    is a mistake — most likely a misspelling that pydantic would then ignore
    as an unknown field — and is rejected rather than added.
    """
    body: dict[str, object] = {
        "id": BOOKING_ID,
        "number": BOOKING_NUMBER,
        "isin": BOOKING_ISIN,
        "assetName": "NVIDIA Corp.",
        "assetShortCode": "NVIDIA CORP. DL-,001",
        "assetQuotation": "UNIT",
        "instrumentType": "SHARE",
        "direction": "ENTERINTOSECACCOUNT",
        "units": 1.0,
        "model": "MARKET",
        "status": "EXECUTED",
        "validityType": "GOOD_FOR_THE_DAY",
        "isCancellable": False,
        "isModifiable": False,
        "creationDateTime": "2024-01-09T08:24:40",
        "executionDateTime": "2024-01-01T23:59:00",
        "executionPrice": 31.4,
        "fee": 0,
        "tradeCurrency": "EUR",
        "partialExecution": False,
        "partialExecutionNumber": 0,
        "partialExecutionSummaryEntry": False,
    }
    unknown = overrides.keys() - body.keys()
    if unknown:
        raise TypeError(f"unknown depot-booking keys: {sorted(unknown)}")
    body.update(overrides)
    return body


def make_depot_booking(**overrides: object) -> Order:
    """Return a typed ``Order`` parsed from the depot-booking wire shape."""
    return Order.model_validate(depot_booking_json(**overrides))

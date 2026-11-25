"""Scrub identifiers out of ``sbplus`` output before an agent reads it.

Reads JSON on stdin, writes the same structure on stdout with sensitive
fields replaced by stable placeholders. Standalone and stdlib-only: the
skill installer copies this file out of the SDK repository, so it must
not import from it.

The filter fails closed. ``PUBLIC_FIELDS`` lists every wire name the SDK
models are known to emit and judged safe to show; anything else is
replaced with ``<REDACTED>`` whether or not it was anticipated. A skill
installed today therefore stays safe against an SDK that grows a field
tomorrow — the cost is that genuinely new fields arrive masked until
this list is updated.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from types import MappingProxyType
from typing import Mapping, Sequence, Union

JsonValue = Union[
    dict[str, "JsonValue"], list["JsonValue"], str, int, float, bool, None
]

_ACCOUNT_NUMBER = "<ACCOUNT_NUMBER>"
_ACCOUNT_ID = "<ACCOUNT_ID>"
_PORTFOLIO_ID = "<PORTFOLIO_ID>"
_CUSTOMER_NAME = "<CUSTOMER_NAME>"
_IBAN = "<IBAN>"
_TOKEN = "<TOKEN>"
_FREE_TEXT = "<FREE_TEXT>"
_REQUEST_PATH = "<REQUEST_PATH>"
_UUID = "<UUID>"
_UNKNOWN = "<REDACTED>"

PLACEHOLDERS: Mapping[str, str] = MappingProxyType(
    {
        "accountNumber": _ACCOUNT_NUMBER,
        "accountNumberForPayment": _ACCOUNT_NUMBER,
        "account_number": _ACCOUNT_NUMBER,
        "custodyAccountNumber": _ACCOUNT_NUMBER,
        "customerNumber": _ACCOUNT_NUMBER,
        "counterPartyAccountNumber": _ACCOUNT_NUMBER,
        "depotNumber": _PORTFOLIO_ID,
        "portfolioId": _PORTFOLIO_ID,
        "portfolioName": _CUSTOMER_NAME,
        "accountId": _ACCOUNT_ID,
        "accountName": _CUSTOMER_NAME,
        "customerId": _ACCOUNT_ID,
        "profileId": "<PROFILE_ID>",
        "deviceId": "<DEVICE_ID>",
        "iban": _IBAN,
        "customerName": _CUSTOMER_NAME,
        "counterPartyName": _CUSTOMER_NAME,
        "firstName": _CUSTOMER_NAME,
        "lastName": _CUSTOMER_NAME,
        "access_token": _TOKEN,
        "refresh_token": _TOKEN,
        "token": _TOKEN,
        "bookingText": _FREE_TEXT,
        "comment1": _FREE_TEXT,
        "comment2": _FREE_TEXT,
        "comment3": _FREE_TEXT,
        "comment4": _FREE_TEXT,
        "instance": _REQUEST_PATH,
    }
)

# Wire names whose sensitivity depends on the object carrying them: the
# marker keys identify the shape, and the rule then applies to that
# object alone. ``id`` is a portfolio's primary key on a portfolio and an
# order's harmless handle on an order; ``value`` is a price on a quote
# and free-form text on a TAN transaction detail.
_CONTEXTUAL_RULES = (
    (
        frozenset(("portfolioName", "portfolioType", "tradingAllowed")),
        "id",
        _PORTFOLIO_ID,
    ),
    (frozenset(("key",)), "value", _FREE_TEXT),
)

# Fields whose value is a map keyed by *data* rather than by wire names:
# an order number in one case, a vendor extension name in the other.
# Classifying that level would delete the whole map, so its keys are kept
# and each value is classified on its own. String values are shape-
# scrubbed, since a bag of vendor-defined keys carries no names to match.
_INDEX_FIELDS = frozenset(("partialExecutionSummaries", "properties"))

PUBLIC_FIELDS = frozenset(
    (
        "absChange",
        "absChangeDay",
        "accountBalance",
        "accountCreditLimit",
        "accountCurrency",
        "accountDetails",
        "accountDetailsCounterParty",
        "accountProduct",
        "accountTransactionList",
        "accounts",
        "additionalInformation",
        "allowedOrderModels",
        "allowedTrailingStopTypes",
        "allowedValidityTypes",
        "amount",
        "arivaNaming",
        "ask",
        "askClose",
        "askPreviousClose",
        "assetDetails",
        "assetName",
        "assetQuotation",
        "assetShortCode",
        "authorized",
        "authorizedReasons",
        "balance",
        "bid",
        "bidClose",
        "bidPreviousClose",
        "bookingDate",
        "buy",
        "buyingPower",
        "calculated",
        "calculatedBeforehand",
        "calculatedTan",
        "canChangeLimit",
        "canChangeModel",
        "canChangeStopLimit",
        "canChangeTrailingStop",
        "canChangeValidityDateTime",
        "cancellable",
        "cancellationType",
        "capabilities",
        "coperitusNaming",
        "correlationId",
        "costValue",
        "costsData",
        "costsOnReturnData",
        "createdAt",
        "createdOn",
        "creationDateTime",
        "cryptoAccounts",
        "currency",
        "currencyShortCode",
        "currentPriceTradeCurrency",
        "currentValues",
        "custodyCountry",
        "custody_country",
        "datetime",
        "detail",
        "details",
        "deviseDetails",
        "direction",
        "displayName",
        "exanteRequestid",
        "exchange",
        "exchangeMappingEntries",
        "exchangeRate",
        "exchangeRateCounter",
        "exchanges",
        "executionDateTime",
        "executionPrice",
        "exp",
        "expires_in",
        "exportType",
        "fee",
        "feeInPaymentCurrency",
        "feeInTradeCurrency",
        "feeTypeId",
        "feeTypeLabel",
        "fees",
        "iat",
        "id",
        "includedInAmount",
        "instrumentType",
        "internalTransactionId",
        "isCancellable",
        "isIndicative",
        "isKidAvailable",
        "isModifiable",
        "isPriipNecessary",
        "isTurboCertificate",
        "isin",
        "items",
        "key",
        "lastPrice",
        "limit",
        "manuallyCalculated",
        "marketValue",
        "marketValueTradeCurrency",
        "mode",
        "model",
        "models",
        "modificationHistory",
        "modificationValues",
        "modification_values",
        "modifiedOn",
        "name",
        "number",
        "numbers",
        "orderData",
        "orderState",
        "orderType",
        "order_data",
        "partialExecution",
        "partialExecutionNumber",
        "partialExecutionOrders",
        "partialExecutionSummaries",
        "partialExecutionSummaryEntry",
        "paymentCurrency",
        "percentage",
        "percentageValue",
        "portfolioType",
        "positionType",
        "price",
        "profitLossAbs",
        "profitLossAbsTradeCurrency",
        "profitLossRel",
        "properties",
        "purchasePriceTradeCurrency",
        "purchaseValue",
        "quality",
        "quantity",
        "quotation",
        "quotationType",
        "realtimePrice",
        "receiverCurrency",
        "referenceId",
        "relChange",
        "relChangeDay",
        "relevantForGrossTrades",
        "relevantForNetTrades",
        "requestNumber",
        "riskHints",
        "securityAccounts",
        "securityDetails",
        "securityIdentifier",
        "sell",
        "senderCurrency",
        "settleAmount",
        "shortCode",
        "size",
        "sourceId",
        "status",
        "statusDetail",
        "stopLimit",
        "stopLimitPriceTrailed",
        "stop_limit",
        "sumOfPartialExecutions",
        "title",
        "token_type",
        "total",
        "totalBuyingPower",
        "totalFee",
        "totalInterest",
        "totalRows",
        "totalTax",
        "tradeAmount",
        "tradeCurrency",
        "tradeDate",
        "tradeable",
        "tradeableReasons",
        "tradingAllowed",
        "trailingStop",
        "trailingStopType",
        "trailing_stop",
        "trailing_stop_type",
        "transactionDirection",
        "transactionFeeShortcode",
        "transactionId",
        "transactionNumber",
        "transactionState",
        "transactionType",
        "type",
        "unitInfo",
        "units",
        "validity",
        "validityDateTime",
        "validityTimestamp",
        "validityType",
        "validityTypes",
        "validity_date_time",
        "validity_type",
        "value",
        "valueDate",
    )
)

# Operator-exported identifiers, keyed by the shape group that masks them.
_ENV_IDENTIFIERS: Mapping[str, str] = MappingProxyType(
    {
        "portfolio": "SMARTBROKER_PORTFOLIO",
        "account": "SMARTBROKER_ACCOUNT",
    }
)

# ``iat`` and ``exp`` mirror the JSON verdict. ``expiry`` has no JSON
# counterpart: it is the ``Refreshed. New expiry:`` line of ``auth 2fa
# refresh``, which only ever reaches the filter as text.
_EPOCH_LABELS = ("iat", "exp", "expiry")
# What the 2FA output puts between a label and its epoch: spaces, a colon,
# or a table rule. No slash, so a path segment named like a label exempts
# nothing; no newline, so a label never vouches for the next line.
_EPOCH_SEPARATOR = "[ \t:|\u2502]*"

_UUID_SHAPE = (
    r"(?P<uuid>\b(?i:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\b)"
)
_IBAN_SHAPE = r"(?P<iban>\b[A-Z]{2}\d{2}[A-Z0-9]{10,30}\b)"
_EPOCH_SHAPE = (
    rf"(?P<epoch>\b(?:{'|'.join(_EPOCH_LABELS)})\b{_EPOCH_SEPARATOR}\d{{10}}\b)"
)
_DIGITS_SHAPE = r"(?P<digits>\b\d{8,}\b)"

# The one shape kept as matched; every other shape is masked.
_KEPT_SHAPE = "epoch"
_SHAPE_PLACEHOLDERS: Mapping[str, str] = MappingProxyType(
    {
        "uuid": _UUID,
        "iban": _IBAN,
        "portfolio": _PORTFOLIO_ID,
        "account": _ACCOUNT_ID,
        "digits": _ACCOUNT_NUMBER,
    }
)

_MASK_ID_HELP = (
    "Mask every bare 'id' key, for payload shapes the sibling rules "
    "do not recognise."
)


def _config_for_object(
    payload: dict[str, JsonValue],
    config: Mapping[str, str],
) -> Mapping[str, str]:
    """Extend ``config`` with the contextual rules this object triggers.

    Args:
        payload: The object whose own keys are about to be scrubbed.
        config: Mapping of field name to placeholder string.

    Returns:
        ``config`` unchanged, or a copy carrying the triggered rules.
    """
    triggered = {
        field: placeholder
        for markers, field, placeholder in _CONTEXTUAL_RULES
        if not markers.isdisjoint(payload)
    }
    if not triggered:
        return config
    return {**config, **triggered}


def redact(payload: JsonValue, config: Mapping[str, str]) -> JsonValue:
    """Replace sensitive and unrecognised fields with stable placeholders.

    Args:
        payload: Parsed JSON value to redact.
        config: Mapping of field name to placeholder string.

    Returns:
        New structure with masked fields replaced; input not mutated.
    """
    if isinstance(payload, dict):
        local = _config_for_object(payload, config)
        return {
            key: _redact_entry(key, entry, local, config)
            for key, entry in payload.items()
        }
    if isinstance(payload, list):
        return [redact(entry, config) for entry in payload]
    return payload


def _redact_entry(
    key: str,
    entry: JsonValue,
    local: Mapping[str, str],
    config: Mapping[str, str],
) -> JsonValue:
    """Decide one key's fate: named mask, recurse, or fail closed.

    Args:
        key: The wire name being considered.
        entry: Its value.
        local: The mask map including any contextual rules this object triggered.
        config: The mask map to carry into nested values.

    Returns:
        A placeholder, or the recursively redacted value.
    """
    masked = local.get(key)
    if masked is not None:
        return masked
    if key in _INDEX_FIELDS:
        return _redact_index(entry, config)
    if key in PUBLIC_FIELDS:
        return redact(entry, config)
    return _UNKNOWN


def _redact_index(payload: JsonValue, config: Mapping[str, str]) -> JsonValue:
    """Redact a map whose keys are data, keeping the keys themselves.

    Args:
        payload: The map value, or anything else if the vendor sent one.
        config: Mapping of field name to placeholder string.

    Returns:
        The map with each value classified on its own terms.
    """
    if not isinstance(payload, dict):
        return redact(payload, config)
    return {key: _redact_indexed_entry(entry, config) for key, entry in payload.items()}


def _redact_indexed_entry(
    entry: JsonValue,
    config: Mapping[str, str],
) -> JsonValue:
    """Classify one value found under a data key.

    Args:
        entry: The value stored against a data key.
        config: Mapping of field name to placeholder string.

    Returns:
        The redacted structure, or a shape-scrubbed string.
    """
    if isinstance(entry, str):
        return scrub_text(entry, keep_epochs=False)
    return redact(entry, config)


def _mask_id_requested(argv: Sequence[str]) -> bool:
    """Parse the command line and report whether ``--mask-id`` was given.

    Args:
        argv: Arguments without the program name.

    Returns:
        True when bare ``id`` keys are to be masked unconditionally.
    """
    parser = argparse.ArgumentParser(prog="redact.py", description=__doc__)
    parser.add_argument("--mask-id", action="store_true", help=_MASK_ID_HELP)
    return bool(parser.parse_args(argv).mask_id)


def scrub_text(text: str, *, keep_epochs: bool = True) -> str:
    """Scrub identifier-shaped tokens out of arbitrary text.

    Used for input that is not JSON — captured stderr, where the CLI's
    own error messages quote the identifier that failed, and commands
    that print text whatever ``-o`` says. Matching by shape is
    best-effort by nature; JSON input takes the exact field-name path in
    :func:`redact` instead. A recognised shape is masked whole and named
    by its shape, since its meaning cannot be known from the text.

    Every shape is matched in one pass over the original text, so a
    shape matched first cannot be broken up by a later one; where two
    could start at the same place, the earlier alternative wins.

    Args:
        text: Arbitrary text to scrub.
        keep_epochs: Whether a ten-digit epoch straight after an ``iat``,
            ``exp`` or ``expiry`` label survives. Only the 2FA commands'
            own output earns that; a string inside a JSON body does not.

    Returns:
        The text with recognised identifier shapes replaced.
    """
    return _text_shapes(keep_epochs=keep_epochs).sub(_placeholder_for, text)


def _placeholder_for(match: re.Match[str]) -> str:
    """Name the shape a match belongs to, failing closed.

    Args:
        match: A match of the plain-text shapes.

    Returns:
        The match itself for the labelled epoch, the shape's placeholder
        otherwise, and ``<REDACTED>`` for a shape that has none.
    """
    if match.lastgroup == _KEPT_SHAPE:
        return match[0]
    return _SHAPE_PLACEHOLDERS.get(match.lastgroup or "", _UNKNOWN)


def _text_shapes(*, keep_epochs: bool) -> re.Pattern[str]:
    """Compile the plain-text shapes, in order of precedence.

    Args:
        keep_epochs: Whether to include the labelled-epoch exemption.

    Returns:
        One pattern whose named groups are the keys of the placeholders.
    """
    literals = [
        f"(?P<{group}>{re.escape(literal)})"
        for group, env_name in _ENV_IDENTIFIERS.items()
        if (literal := os.environ.get(env_name, ""))
    ]
    epochs = [_EPOCH_SHAPE] if keep_epochs else []
    shapes = [_UUID_SHAPE, _IBAN_SHAPE, *literals, *epochs, _DIGITS_SHAPE]
    return re.compile("|".join(shapes))


def _write(text: str) -> None:
    """Write UTF-8 bytes, so the codec never depends on the operator's locale."""
    sys.stdout.buffer.write(text.encode("utf-8"))
    sys.stdout.buffer.flush()


def main() -> None:
    """Filter stdin through :func:`redact` onto stdout."""
    config = dict(PLACEHOLDERS)
    if _mask_id_requested(sys.argv[1:]):
        config["id"] = _PORTFOLIO_ID
    raw = sys.stdin.buffer.read().decode("utf-8", errors="replace")
    try:
        parsed: JsonValue = json.loads(raw)
    except ValueError:
        _write(scrub_text(raw))
        return
    _write(f"{json.dumps(redact(parsed, config), indent=2)}\n")


if __name__ == "__main__":
    main()

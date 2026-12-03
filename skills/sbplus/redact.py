"""Scrub identifiers out of ``sbplus`` output before an agent reads it.

Reads JSON on stdin — one document or several back to back, terminal
colour codes and all — and writes the same structure on stdout with
sensitive fields replaced by stable placeholders. Standalone and
stdlib-only: the skill installer copies this file out of the SDK
repository, so it must not import from it.

The filter fails closed. ``PUBLIC_FIELDS`` lists every wire name the SDK
models are known to emit and judged safe to show; anything else is
replaced with ``<REDACTED>`` whether or not it was anticipated. A skill
installed today therefore stays safe against an SDK that grows a field
tomorrow — the cost is that genuinely new fields arrive masked until
this list is updated.

Input that is not JSON has no field names to judge, so it is refused:
the filter prints only ``<UNPARSEABLE n bytes>`` and exits 65. ``--text``
accepts plain text instead — ``auth status`` and ``auth list`` output —
and scrubs it by shape, a far weaker guarantee;
JSON objects embedded in that text are still judged by field name. Input
that parses as JSON is judged by field name either way. A usage error
exits 64.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from functools import partial
from types import MappingProxyType
from typing import Callable, Mapping, NoReturn, Sequence, Union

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
        "detail": _FREE_TEXT,
        "message": _FREE_TEXT,
        "instance": _REQUEST_PATH,
    }
)

# Wire names whose sensitivity depends on the object carrying them: the
# marker keys identify the shape, and the rule then applies to that
# object alone. ``id`` is a portfolio's primary key on a portfolio and an
# order's harmless handle on an order; ``value`` is a price on a quote
# and free-form text on a key/value detail pair.
_CONTEXTUAL_RULES = (
    (
        frozenset(("portfolioName", "portfolioType", "tradingAllowed")),
        "id",
        _PORTFOLIO_ID,
    ),
    (frozenset(("key",)), "value", _FREE_TEXT),
)

_DIGITS_ONLY = re.compile("[0-9]+")
_UUID_ONLY = re.compile(
    "(?i:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})"
)

# Error prose can quote the submitted value, a name or a short account
# number no shape catches, so ``detail`` and a violation's ``message`` are
# masked by name. These members are kept only while they hold a value
# known to quote nothing, and masked whole otherwise.
#
# Spelled out rather than read from http.HTTPStatus, whose wording follows
# the running Python: 3.13 moved 413, 414, 416 and 422 to the RFC 9110
# phrases. A server may send either, so both are kept on every version.
_REASON_PHRASES = frozenset(
    (
        "Continue|Switching Protocols|Processing|Early Hints|OK|Created|Accepted|"
        "Non-Authoritative Information|No Content|Reset Content|Partial Content|"
        "Multi-Status|Already Reported|IM Used|Multiple Choices|Moved Permanently|"
        "Found|See Other|Not Modified|Use Proxy|Temporary Redirect|Permanent Redirect|"
        "Bad Request|Unauthorized|Payment Required|Forbidden|Not Found|"
        "Method Not Allowed|Not Acceptable|Proxy Authentication Required|"
        "Request Timeout|Conflict|Gone|Length Required|Precondition Failed|"
        "Request Entity Too Large|Content Too Large|Request-URI Too Long|URI Too Long|"
        "Unsupported Media Type|Requested Range Not Satisfiable|Range Not Satisfiable|"
        "Expectation Failed|I'm a Teapot|Misdirected Request|Unprocessable Entity|"
        "Unprocessable Content|Locked|Failed Dependency|Too Early|Upgrade Required|"
        "Precondition Required|Too Many Requests|Request Header Fields Too Large|"
        "Unavailable For Legal Reasons|Internal Server Error|Not Implemented|"
        "Bad Gateway|Service Unavailable|Gateway Timeout|HTTP Version Not Supported|"
        "Variant Also Negotiates|Insufficient Storage|Loop Detected|Not Extended|"
        "Network Authentication Required"
    ).split("|")
)
_ATTRIBUTE_PATH = re.compile(
    r"[A-Za-z_][A-Za-z0-9_]*(?:\[[0-9]+\])*(?:\.[A-Za-z_][A-Za-z0-9_]*(?:\[[0-9]+\])*)*"
)
_ATTRIBUTE_SEGMENT = re.compile("[A-Za-z_][A-Za-z0-9_]*")


def _is_reason_phrase(text: str) -> bool:
    """Report whether a title is a standard HTTP reason phrase."""
    return text in _REASON_PHRASES


def _is_attribute_path(text: str) -> bool:
    """Report whether an attribute is a dotted path made only of wire names."""
    if not _ATTRIBUTE_PATH.fullmatch(text):
        return False
    known = PUBLIC_FIELDS | PLACEHOLDERS.keys()
    return all(name in known for name in _ATTRIBUTE_SEGMENT.findall(text))


# Prices, amounts and rates arrive as strings in the models; a whole
# decimal is a quantity, not an identifier, however many digits it has.
_DECIMAL_ONLY = re.compile("-?[0-9]+[.,][0-9]+")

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
        "canChangeLimit",
        "canChangeModel",
        "canChangeStopLimit",
        "canChangeTrailingStop",
        "canChangeValidityDateTime",
        "cancellable",
        "cancellationType",
        "capabilities",
        "coperitusNaming",
        "costValue",
        "costsData",
        "costsOnReturnData",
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
        "expires_in",
        "exportType",
        "fee",
        "feeInPaymentCurrency",
        "feeInTradeCurrency",
        "feeTypeId",
        "feeTypeLabel",
        "fees",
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
        "lastPrice",
        "limit",
        "manuallyCalculated",
        "marketValue",
        "marketValueTradeCurrency",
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
        "refresh_expires_in",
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

# A member rule judges the value of one member its schema keeps; a schema
# names the members kept in one object and the rule for each. A member it
# does not name is masked, and a name masked anywhere is masked first.
_Rule = Callable[[JsonValue, Mapping[str, str]], JsonValue]
_Schema = Mapping[str, _Rule]


def _any_value(entry: JsonValue, config: Mapping[str, str]) -> JsonValue:
    """Judge a public member's value: objects by the public schema, strings by shape.

    A field judged safe can still quote an identifier — an asset name or
    a reason is text the vendor writes — so the shapes the text path masks
    are masked in every string too, without the epoch exemption, which is
    for labelled plain text only.

    Args:
        entry: The value of a key judged safe, or of a data key.
        config: Mapping of field name to placeholder string.

    Returns:
        The redacted structure, a shape-scrubbed string, or the scalar.
    """
    if isinstance(entry, dict):
        return _redact_object(entry, config, _PUBLIC_SCHEMA)
    if isinstance(entry, list):
        return [_any_value(member, config) for member in entry]
    if isinstance(entry, str):
        return _scrub_kept(entry)
    return entry


def _text(entry: JsonValue, config: Mapping[str, str]) -> JsonValue:
    """Keep a string, shape-scrubbed; mask a value of any other type."""
    return _scrub_kept(entry) if isinstance(entry, str) else _UNKNOWN


def _verbatim(
    shape: re.Pattern[str],
    entry: JsonValue,
    config: Mapping[str, str],
) -> JsonValue:
    """Keep a vendor-formatted handle whole while it has its shape.

    Args:
        shape: The whole-value pattern the vendor formats it in.
        entry: The member's value.
        config: Mapping of field name to placeholder string.

    Returns:
        The value itself, or the value judged like any public member.
    """
    if isinstance(entry, str) and shape.fullmatch(entry):
        return entry
    return _any_value(entry, config)


def _vouched(
    is_safe: Callable[[str], bool],
    placeholder: str,
    entry: JsonValue,
    config: Mapping[str, str],
) -> JsonValue:
    """Keep a string its check vouches for; mask anything else whole.

    Args:
        is_safe: Whether a string is known to quote nothing.
        placeholder: What replaces a value the check does not vouch for.
        entry: The member's value.
        config: Mapping of field name to placeholder string.

    Returns:
        The value itself, or ``placeholder``.
    """
    if isinstance(entry, str) and is_safe(entry):
        return entry
    return placeholder


def _index(entry: JsonValue, config: Mapping[str, str]) -> JsonValue:
    """Redact a map whose keys are data, keeping the keys themselves.

    Args:
        entry: The map value, or anything else if the vendor sent one.
        config: Mapping of field name to placeholder string.

    Returns:
        The map with each value judged like a public member.
    """
    if not isinstance(entry, dict):
        return _any_value(entry, config)
    redacted: dict[str, JsonValue] = {}
    for key, member in entry.items():
        distinct = _distinct_key(_scrub_index_key(key), redacted)
        redacted[distinct] = _any_value(member, config)
    return redacted


def _object_of(
    schema: _Schema,
    entry: JsonValue,
    config: Mapping[str, str],
) -> JsonValue:
    """Judge an object against a schema of its own; mask anything else.

    Args:
        schema: The members kept in the object.
        entry: The member's value.
        config: Mapping of field name to placeholder string.

    Returns:
        The judged object, or ``<REDACTED>`` for a value that is not one.
    """
    if not isinstance(entry, dict):
        return _UNKNOWN
    return _redact_object(entry, config, schema)


def _list_of(rule: _Rule, entry: JsonValue, config: Mapping[str, str]) -> JsonValue:
    """Judge every element of a list by one rule; mask anything else.

    Args:
        rule: The rule each element is judged by.
        entry: The member's value.
        config: Mapping of field name to placeholder string.

    Returns:
        The judged list, or ``<REDACTED>`` for a value that is not one.
    """
    if not isinstance(entry, list):
        return _UNKNOWN
    return [rule(element, config) for element in entry]


# A problem body's ``properties`` bag is vendor-defined: only the
# extension members the SDK reads out of it are kept, at the level and of
# the type it reads them, and a name that is public elsewhere earns
# nothing. A violation's ``message`` is masked by name as prose.
_VIOLATION_SCHEMA: _Schema = MappingProxyType(
    {"attribute": partial(_vouched, _is_attribute_path, _UNKNOWN)}
)
_PROPERTIES_SCHEMA: _Schema = MappingProxyType(
    {
        "messageKey": _text,
        "violations": partial(_list_of, partial(_object_of, _VIOLATION_SCHEMA)),
    }
)

# Fields whose value is a map rather than a model: keyed by *data* — order
# numbers, kept for the reason ``number`` is — or by vendor extension
# names judged against a schema of their own. Judging either level by the
# public names would delete or misjudge the whole map.
_MAP_RULES: _Schema = MappingProxyType(
    {
        "partialExecutionSummaries": _index,
        "properties": partial(_object_of, _PROPERTIES_SCHEMA),
    }
)

# Public fields read by a rule of their own. A handle or a timestamp the
# vendor formats is kept verbatim while it has the vendor's shape: the
# order number an agent passes to ``orders get`` and ``orders cancel``,
# the request id it passes to ``cost-report estimate``, and fourteen-digit
# dates. A title is kept only while it is a standard reason phrase.
_VALUE_RULES: _Schema = MappingProxyType(
    {
        "exanteRequestid": partial(_verbatim, _UUID_ONLY),
        "number": partial(_verbatim, _DIGITS_ONLY),
        "tradeDate": partial(_verbatim, _DIGITS_ONLY),
        "valueDate": partial(_verbatim, _DIGITS_ONLY),
        "title": partial(_vouched, _is_reason_phrase, _FREE_TEXT),
    }
)

# The schema every object without one of its own is judged by.
_PUBLIC_SCHEMA: _Schema = MappingProxyType(
    {
        name: _MAP_RULES.get(name) or _VALUE_RULES.get(name) or _any_value
        for name in PUBLIC_FIELDS
    }
)

# Operator-exported identifiers, keyed by the shape group that masks them.
_ENV_IDENTIFIERS: Mapping[str, str] = MappingProxyType(
    {
        "portfolio": "SMARTBROKER_PORTFOLIO",
        "account": "SMARTBROKER_ACCOUNT",
    }
)

# The labels the text output of earlier releases' ``auth 2fa`` commands
# put before an epoch; an installed filter still meets that output. No
# JSON body carries them any more, so the JSON path masks them.
_EPOCH_LABELS = ("iat", "exp", "expiry")
# What that output puts between a label and its epoch: spaces, a colon,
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
_TEXT_HELP = (
    "Accept plain text as well: auth status and auth list output. Text "
    "is scrubbed by shape only; JSON objects inside it are still judged "
    "by field name."
)
# EX_DATAERR and EX_USAGE from sysexits.h. Outside 1-11, which sbplus
# itself returns, so a pipeline's status says which of the two failed;
# argparse's own 2 would read as an sbplus usage error.
_EXIT_UNPARSEABLE = 65
_EXIT_USAGE = 64
_UNPARSEABLE_HINT = (
    "redact.py: the input is not JSON, or is nested too deeply, so none of it "
    "was printed. --text is only for auth status or auth list output. For "
    "anything else, report this notice to the operator; never add --text to "
    "get past it, and never run the command without the filter.\n"
)
_JSON_BLANK = re.compile("[ \t\r\n]*")
# sbplus output nests a handful of levels. The limit is the filter's own
# because the json module's depends on the interpreter: 3.11 gives up near
# 1000 levels, while 3.14 measures the C stack and can parse 100000.
_MAX_DEPTH = 64

# CSI (colour and cursor), OSC (hyperlinks and titles) and the remaining
# two-byte escapes: what Rich writes when FORCE_COLOR is set on a pipe.
# CSI and OSC also have one-character C1 introducers, and OSC a C1
# terminator, which a terminal honours just the same.
_ANSI_ESCAPE = re.compile(
    r"(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]"
    r"|(?:\x1b\]|\x9d)[^\x07\x1b\x9c]*(?:\x07|\x1b\\|\x9c)"
    r"|\x1b[@-Z\\-_]"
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

    A value reached without a key has no field name to be judged by, so a
    scalar at the top of the document, or in a top-level array, is masked
    outright.

    Args:
        payload: Parsed JSON document to redact.
        config: Mapping of field name to placeholder string.

    Returns:
        New structure with masked fields replaced; input not mutated.
    """
    if isinstance(payload, dict):
        return _redact_object(payload, config, _PUBLIC_SCHEMA)
    if isinstance(payload, list):
        return [redact(entry, config) for entry in payload]
    return _UNKNOWN


def _redact_object(
    payload: dict[str, JsonValue],
    config: Mapping[str, str],
    schema: _Schema,
) -> JsonValue:
    """Judge each key of one object against the schema for its level.

    A key is shape-scrubbed as well, since one that is data rather than a
    wire name can be an identifier. No classified wire name has a shape,
    so only a key judged unknown, whose value is masked anyway, changes.

    Args:
        payload: The object to redact.
        config: Mapping of field name to placeholder string.
        schema: The members kept in this object and the rule for each.

    Returns:
        The object with every key judged and scrubbed.
    """
    local = _config_for_object(payload, config)
    return {
        _scrub_key(key): _redact_entry(key, entry, local, config, schema)
        for key, entry in payload.items()
    }


def _redact_entry(
    key: str,
    entry: JsonValue,
    local: Mapping[str, str],
    config: Mapping[str, str],
    schema: _Schema,
) -> JsonValue:
    """Decide one key's fate: named mask, its schema's rule, or fail closed.

    Args:
        key: The wire name being considered.
        entry: Its value.
        local: The mask map including any contextual rules this object triggered.
        config: The mask map to carry into nested values.
        schema: The members kept in the object holding it.

    Returns:
        A placeholder, or the value as its rule judges it.
    """
    masked = local.get(key)
    if masked is not None:
        return masked
    rule = schema.get(key)
    if rule is None:
        return _UNKNOWN
    return rule(entry, config)


def _scrub_index_key(key: str) -> str:
    """Keep an order-number key whole; scrub any other key like a non-wire name."""
    if _DIGITS_ONLY.fullmatch(key):
        return key
    return _scrub_key(key)


def _scrub_key(key: str) -> str:
    """Shape-scrub a key decoded out of JSON, its escape codes removed first."""
    return scrub_text(_strip_ansi(key), keep_epochs=False)


def _distinct_key(key: str, taken: Mapping[str, JsonValue]) -> str:
    """Number a key that collides with one already taken, so neither is lost.

    Two keys that scrub alike would otherwise overwrite each other, and an
    index's values are summaries worth keeping, not masked placeholders.
    """
    candidate = key
    suffix = 1
    while candidate in taken:
        suffix += 1
        candidate = f"{key} #{suffix}"
    return candidate


def _scrub_kept(text: str) -> str:
    """Shape-scrub a string a field-name rule kept, sparing a whole decimal."""
    plain = _strip_ansi(text)
    if _DECIMAL_ONLY.fullmatch(plain):
        return plain
    return scrub_text(plain, keep_epochs=False)


def _parse_options(argv: Sequence[str]) -> argparse.Namespace:
    """Parse the command line.

    Args:
        argv: Arguments without the program name.

    Returns:
        ``mask_id`` and ``text``, each True when its flag was given.
    """
    parser = _UsageParser(prog="redact.py", description=__doc__)
    parser.add_argument("--mask-id", action="store_true", help=_MASK_ID_HELP)
    parser.add_argument("--text", action="store_true", help=_TEXT_HELP)
    return parser.parse_args(argv)


class _UsageParser(argparse.ArgumentParser):
    """An argument parser whose usage errors exit 64, not argparse's 2."""

    def error(self, message: str) -> NoReturn:
        """Print the usage and the error, then exit with ``EX_USAGE``.

        Args:
            message: What argparse found wrong with the arguments.
        """
        self.print_usage(sys.stderr)
        self.exit(_EXIT_USAGE, f"{self.prog}: error: {message}\n")


def scrub_text(text: str, *, keep_epochs: bool = True) -> str:
    """Scrub identifier-shaped tokens out of arbitrary text.

    Used, when ``--text`` allows it, for input that is not JSON: the
    commands that print text whatever ``-o`` says. Matching by shape is best-effort by nature; JSON input takes
    the exact field-name path in :func:`redact` instead. A recognised
    shape is masked whole and named by its shape, since its meaning
    cannot be known from the text.

    The caller removes terminal escape sequences first: one placed right
    before a number or a UUID hides the word boundary its shape starts
    with. :func:`main` strips the raw input, and a string decoded out of
    JSON is stripped where it is scrubbed.

    Every shape is matched in one pass over the original text, so a
    shape matched first cannot be broken up by a later one; where two
    could start at the same place, the earlier alternative wins.

    Args:
        text: Arbitrary text to scrub.
        keep_epochs: Whether a ten-digit epoch straight after an ``iat``,
            ``exp`` or ``expiry`` label survives. Only plain-text output
            earns that; a string inside a JSON body does not.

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


def _strip_ansi(text: str) -> str:
    """Remove terminal escape sequences, which hide a shape's word boundary."""
    return _ANSI_ESCAPE.sub("", text)


def _documents(text: str) -> list[JsonValue] | None:
    """Split the input into the JSON documents it holds, back to back.

    Args:
        text: The whole input, escape sequences already removed.

    Returns:
        Every document in order, an empty list for blank input, or None
        when any part of the text is not JSON.
    """
    decoder = json.JSONDecoder()
    documents: list[JsonValue] = []
    position = _skip_blank(text, 0)
    while position < len(text):
        try:
            document, position = _decode(decoder, text, position)
        except ValueError:
            return None
        documents.append(document)
        position = _skip_blank(text, position)
    return documents


def _decode(
    decoder: json.JSONDecoder,
    text: str,
    position: int,
) -> tuple[JsonValue, int]:
    """Decode the JSON value at ``position``, refusing one nested too deeply.

    Raises:
        ValueError: If the text there is not JSON.
        RecursionError: If a value sits more than ``_MAX_DEPTH`` levels down,
            or the parser gives up first, as it may past the limit.
    """
    document, end = decoder.raw_decode(text, position)
    pending: list[tuple[JsonValue, int]] = [(document, 1)]
    while pending:
        node, depth = pending.pop()
        if not isinstance(node, (dict, list)):
            continue
        if depth > _MAX_DEPTH:
            raise RecursionError(f"nested more than {_MAX_DEPTH} levels")
        children = node.values() if isinstance(node, dict) else node
        pending.extend((child, depth + 1) for child in children)
    return document, end


def _skip_blank(text: str, position: int) -> int:
    """Return the first index from ``position`` on that is not JSON whitespace."""
    blank = _JSON_BLANK.match(text, position)
    return blank.end() if blank else position


def _render(document: JsonValue, config: Mapping[str, str]) -> str:
    """Redact one document and format it the way a single document prints."""
    return f"{json.dumps(redact(document, config), indent=2)}\n"


def _scrub_mixed(text: str, config: Mapping[str, str]) -> str:
    """Scrub text by shape, but judge each JSON object inside it by field name.

    An array is reached through the objects it holds, so bracketed text
    such as ``[404]`` stays text.

    Args:
        text: The whole input, escape sequences already removed.
        config: Mapping of field name to placeholder string.

    Returns:
        The text shape-scrubbed, each embedded object replaced by its
        redacted form on one line.
    """
    decoder = json.JSONDecoder()
    pieces: list[str] = []
    copied = 0
    brace = text.find("{")
    while brace != -1:
        found = _object_at(decoder, text, brace)
        if found is None:
            brace = text.find("{", brace + 1)
            continue
        document, end = found
        pieces.append(scrub_text(text[copied:brace]))
        pieces.append(json.dumps(redact(document, config)))
        copied = end
        brace = text.find("{", copied)
    pieces.append(scrub_text(text[copied:]))
    return "".join(pieces)


def _object_at(
    decoder: json.JSONDecoder,
    text: str,
    position: int,
) -> tuple[JsonValue, int] | None:
    """Decode a non-empty JSON object starting at ``position``, with where it ends."""
    try:
        document, end = _decode(decoder, text, position)
    except ValueError:
        return None
    if isinstance(document, dict) and document:
        return document, end
    return None


def _filter(text: str, config: Mapping[str, str], *, accept_text: bool) -> str | None:
    """Redact the whole input, or return None when it must be refused.

    Args:
        text: The whole input, escape sequences already removed.
        config: Mapping of field name to placeholder string.
        accept_text: Whether ``--text`` was given.

    Returns:
        What to print, or None when the input is not JSON and ``--text``
        does not admit text.
    """
    documents = _documents(text)
    if documents is not None:
        return "".join(_render(document, config) for document in documents)
    if accept_text:
        return _scrub_mixed(text, config)
    return None


def _refuse(size: int) -> None:
    """Print the notice in place of the input, explain on stderr, and exit 65."""
    _write(f"<UNPARSEABLE {size} bytes>\n")
    sys.stderr.write(_UNPARSEABLE_HINT)
    sys.exit(_EXIT_UNPARSEABLE)


def main() -> None:
    """Filter stdin onto stdout: JSON by field name, text by shape with ``--text``."""
    options = _parse_options(sys.argv[1:])
    config = dict(PLACEHOLDERS)
    if options.mask_id:
        config["id"] = _PORTFOLIO_ID
    raw = sys.stdin.buffer.read()
    text = _strip_ansi(raw.decode("utf-8-sig", errors="replace"))
    try:
        filtered = _filter(text, config, accept_text=bool(options.text))
    except RecursionError:
        filtered = None
    if filtered is None:
        _refuse(len(raw))
        return
    _write(filtered)


if __name__ == "__main__":
    main()

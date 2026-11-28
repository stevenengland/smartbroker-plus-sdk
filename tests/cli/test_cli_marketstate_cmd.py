"""Tests for the marketstate CLI command."""

from tests._fake_broker import (
    B2B,
    FakeBroker,
)
from tests.cli._harness import (
    Sbplus,
)

_MARKETSTATE = f"{B2B}/marketstate"
_ISIN = "XC000A2YY6Q6"


def _marketstate_json(isin: str = _ISIN, currency: str = "EUR") -> dict[str, object]:
    return {
        "isin": isin,
        "currency": currency,
        "bid": {"value": 85000.0},
        "ask": {"value": 85050.0},
    }


def _marketstate_wide_json() -> dict[str, object]:
    return {
        "isin": _ISIN,
        "currency": "EUR",
        "bid": {
            "value": 85000.0,
            "quantity": 1.5,
            "datetime": "2024-01-01T12:00:00",
        },
        "ask": {
            "value": 85050.0,
            "quantity": 2.0,
            "datetime": "2024-01-01T12:00:01",
        },
        "quality": "REALTIME",
    }


def test_marketstate_help(sbplus: Sbplus) -> None:
    result = sbplus("marketstate", "--help")
    assert result.exit_code == 0
    assert "crypto-prices" in result.output


def test_marketstate_crypto_prices_subcommand_exists(sbplus: Sbplus) -> None:
    result = sbplus("marketstate", "crypto-prices", "--help")
    assert result.exit_code == 0
    assert "ISIN" in result.output


def test_marketstate_crypto_prices_help_states_the_scope(sbplus: Sbplus) -> None:
    result = sbplus("marketstate", "crypto-prices", "--help")

    help_text = result.flat

    assert "Baader crypto feed only" in help_text
    assert "securities ISIN" in help_text


def test_marketstate_crypto_prices_requests_the_isin(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    route = serve.on("GET", _MARKETSTATE, json=_marketstate_json())

    result = sbplus("-o", "table", "marketstate", "crypto-prices", _ISIN)

    assert result.exit_code == 0, result.output
    assert [dict(req.url.params) for req in route.requests] == [{"isin": _ISIN}]


def test_marketstate_crypto_prices_renders_isin(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    serve.on("GET", _MARKETSTATE, json=_marketstate_json())

    result = sbplus("-o", "table", "marketstate", "crypto-prices", _ISIN)

    assert result.exit_code == 0, result.output
    assert _ISIN in result.stdout


def test_marketstate_crypto_prices_renders_currency(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    serve.on("GET", _MARKETSTATE, json=_marketstate_json())

    result = sbplus("-o", "table", "marketstate", "crypto-prices", _ISIN)

    assert result.exit_code == 0, result.output
    assert "EUR" in result.stdout


def test_marketstate_crypto_prices_bid_none_renders_empty(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    serve.on("GET", _MARKETSTATE, json={"isin": _ISIN, "currency": "EUR"})

    result = sbplus("-o", "table", "marketstate", "crypto-prices", _ISIN)

    assert result.exit_code == 0, result.output
    assert "None" not in result.stdout


def test_marketstate_crypto_prices_wide_new_columns(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    serve.on("GET", _MARKETSTATE, json=_marketstate_wide_json())

    result = sbplus("-o", "wide", "marketstate", "crypto-prices", _ISIN)

    assert result.exit_code == 0, result.output
    for header in (
        "Bid Quantity",
        "Ask Quantity",
        "Bid Datetime",
        "Ask Datetime",
        "Quality",
    ):
        assert header in result.stdout, f"Missing wide column header: {header!r}"


def test_marketstate_crypto_prices_detail_renders_labelled_fields(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    serve.on("GET", _MARKETSTATE, json=_marketstate_wide_json())

    result = sbplus("--output", "detail", "marketstate", "crypto-prices", _ISIN)

    assert result.exit_code == 0, result.output
    for label in (
        "ISIN:",
        "Currency:",
        "Quality:",
        "Value:",
        "Quantity:",
        "Datetime:",
    ):
        assert label in result.stdout, f"Missing label: {label!r}"
    assert "REALTIME" in result.stdout
    assert "85000.0" in result.stdout
    assert "85050.0" in result.stdout


def test_marketstate_crypto_prices_detail_does_not_dump_raw_nested_dict(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    serve.on("GET", _MARKETSTATE, json=_marketstate_wide_json())

    result = sbplus("--output", "detail", "marketstate", "crypto-prices", _ISIN)

    assert result.exit_code == 0, result.output
    assert "'value':" not in result.stdout
    assert "{'datetime'" not in result.stdout


def test_marketstate_crypto_prices_wide_bare_quote_renders_blanks(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    serve.on("GET", _MARKETSTATE, json=_marketstate_json())

    result = sbplus("-o", "wide", "marketstate", "crypto-prices", _ISIN)

    assert result.exit_code == 0, result.output
    assert "Bid Quantity" in result.stdout
    assert "None" not in result.stdout

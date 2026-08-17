"""Tests for the marketstate CLI command."""

from io import StringIO
from typing import Any

import smartbroker_plus_sdk._cli._marketstate_cmd as marketstate_cmd_mod
from mockito import when
from rich.console import Console
from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._marketstate_cmd import _MARKETSTATE_VIEW
from smartbroker_plus_sdk._cli._output import render_detail
from smartbroker_plus_sdk._cli._output_format import OutputFormat
from smartbroker_plus_sdk import Marketstate


class _FakeMarketstateResource:
    def __init__(self, record: Marketstate) -> None:
        self._record = record

    def get_crypto_prices(self, isin: str) -> Marketstate:
        return self._record


class _FakeClient:
    def __init__(self, record: Marketstate) -> None:
        self.marketstate = _FakeMarketstateResource(record)


def _marketstate(isin: str = "XC000A2YY6Q6", currency: str = "EUR") -> Marketstate:
    return Marketstate.model_validate(
        {
            "isin": isin,
            "currency": currency,
            "bid": {"value": 85000.0},
            "ask": {"value": 85050.0},
        }
    )


def test_marketstate_help(runner: Any) -> None:
    result = runner.invoke(app, ["marketstate", "--help"])
    assert result.exit_code == 0
    assert "crypto-prices" in result.output


def test_marketstate_crypto_prices_subcommand_exists(runner: Any) -> None:
    result = runner.invoke(app, ["marketstate", "crypto-prices", "--help"])
    assert result.exit_code == 0
    assert "ISIN" in result.output


def test_marketstate_crypto_prices_help_states_the_scope(runner: Any) -> None:
    result = runner.invoke(app, ["marketstate", "crypto-prices", "--help"])

    help_text = " ".join(result.output.split())

    assert "Baader crypto feed only" in help_text
    assert "securities ISIN" in help_text


def test_marketstate_crypto_prices_renders_isin(runner: Any) -> None:
    isin = "XC000A2YY6Q6"
    when(marketstate_cmd_mod).make_client(...).thenReturn(
        _FakeClient(_marketstate(isin=isin))
    )

    result = runner.invoke(app, ["marketstate", "crypto-prices", isin])

    assert result.exit_code == 0
    assert isin in result.output


def test_marketstate_crypto_prices_renders_currency(runner: Any) -> None:
    isin = "XC000A2YY6Q6"
    when(marketstate_cmd_mod).make_client(...).thenReturn(
        _FakeClient(_marketstate(isin=isin))
    )

    result = runner.invoke(app, ["marketstate", "crypto-prices", isin])

    assert result.exit_code == 0
    assert "EUR" in result.output


def test_marketstate_crypto_prices_bid_none_renders_empty(runner: Any) -> None:
    isin = "XC000A2YY6Q6"
    record = Marketstate.model_validate({"isin": isin, "currency": "EUR"})
    when(marketstate_cmd_mod).make_client(...).thenReturn(_FakeClient(record))

    result = runner.invoke(app, ["marketstate", "crypto-prices", isin])

    assert result.exit_code == 0


def _make_marketstate_wide() -> Marketstate:
    return Marketstate.model_validate(
        {
            "isin": "XC000A2YY6Q6",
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
    )


def _wide_marketstate_output() -> str:
    import smartbroker_plus_sdk._cli._output as _output_mod

    buf = StringIO()
    orig = _output_mod._console
    _output_mod._console = Console(
        file=buf, width=300, no_color=True, force_terminal=False, legacy_windows=False
    )
    try:
        cli_ctx = CliContext(output_format=OutputFormat.WIDE)
        render_detail(cli_ctx, _make_marketstate_wide(), view=_MARKETSTATE_VIEW)
        return buf.getvalue()
    finally:
        _output_mod._console = orig


def test_marketstate_crypto_prices_wide_new_columns() -> None:
    output = _wide_marketstate_output()
    for header in (
        "Bid Quantity",
        "Ask Quantity",
        "Bid Datetime",
        "Ask Datetime",
        "Quality",
    ):
        assert header in output, f"Missing wide column header: {header!r}"


def test_marketstate_crypto_prices_detail_renders_labelled_fields(
    runner: Any,
) -> None:
    isin = "XC000A2YY6Q6"
    when(marketstate_cmd_mod).make_client(...).thenReturn(
        _FakeClient(_make_marketstate_wide())
    )

    result = runner.invoke(
        app, ["--output", "detail", "marketstate", "crypto-prices", isin]
    )

    assert result.exit_code == 0
    for label in (
        "ISIN:",
        "Currency:",
        "Quality:",
        "Value:",
        "Quantity:",
        "Datetime:",
    ):
        assert label in result.output, f"Missing label: {label!r}"
    assert "REALTIME" in result.output
    assert "85000.0" in result.output
    assert "85050.0" in result.output


def test_marketstate_crypto_prices_detail_does_not_dump_raw_nested_dict(
    runner: Any,
) -> None:
    isin = "XC000A2YY6Q6"
    when(marketstate_cmd_mod).make_client(...).thenReturn(
        _FakeClient(_make_marketstate_wide())
    )

    result = runner.invoke(
        app, ["--output", "detail", "marketstate", "crypto-prices", isin]
    )

    assert result.exit_code == 0
    assert "'value':" not in result.output
    assert "{'datetime'" not in result.output

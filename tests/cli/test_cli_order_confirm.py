"""Tests for the order confirm helper."""

import typer
import pytest
from mockito import when

import smartbroker_plus_sdk._cli._order_confirm as confirm_mod
from smartbroker_plus_sdk._cli._order_confirm import confirm_place


def _basic_order_data() -> dict[str, object]:
    return {
        "transactionDirection": "BUY",
        "numbers": 1.0,
        "isin": "US0378331005",
        "exchange": "EDG",
        "orderType": "MARKET",
    }


def _basic_order_data_with_totals() -> dict[str, object]:
    return {
        "transactionDirection": "BUY",
        "numbers": 1.0,
        "isin": "US0378331005",
        "exchange": "EDG",
        "orderType": "MARKET",
        "totalFee": "0.99",
        "totalTax": "0.00",
        "settleAmount": "52.32",
    }


def _realtime_order_data() -> dict[str, object]:
    return {
        "transactionDirection": "SELL",
        "numbers": 2.5,
        "isin": "DE0001234567",
        "exchange": "XETRA",
    }


class TestAutoYes:
    def test_auto_yes_returns_true_without_prompting(self) -> None:
        when(typer).prompt(...).thenRaise(AssertionError("prompt must not be called"))
        result = confirm_place(_basic_order_data(), auto_yes=True)
        assert result is True


class TestPromptYes:
    def test_y_answer_returns_true(self) -> None:
        when(confirm_mod).typer_prompt(...).thenReturn("y")

        result = confirm_place(_basic_order_data(), auto_yes=False)

        assert result is True

    def test_uppercase_y_returns_true(self) -> None:
        when(confirm_mod).typer_prompt(...).thenReturn("Y")

        result = confirm_place(_basic_order_data(), auto_yes=False)

        assert result is True

    def test_n_returns_false(self) -> None:
        when(confirm_mod).typer_prompt(...).thenReturn("n")

        result = confirm_place(_basic_order_data(), auto_yes=False)

        assert result is False

    def test_empty_input_returns_false(self) -> None:
        when(confirm_mod).typer_prompt(...).thenReturn("")

        result = confirm_place(_basic_order_data(), auto_yes=False)

        assert result is False


class TestSummaryContent:
    def test_basic_keys_appear_in_output(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        when(confirm_mod).typer_prompt(...).thenReturn("n")

        confirm_place(_basic_order_data(), auto_yes=False)

        captured = capsys.readouterr()
        assert "BUY" in captured.out
        assert "1.0" in captured.out
        assert "US0378331005" in captured.out
        assert "EDG" in captured.out
        assert "MARKET" in captured.out

    def test_realtime_keys_appear_in_output(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        when(confirm_mod).typer_prompt(...).thenReturn("n")

        confirm_place(_realtime_order_data(), auto_yes=False)

        captured = capsys.readouterr()
        assert "SELL" in captured.out
        assert "2.5" in captured.out
        assert "DE0001234567" in captured.out
        assert "XETRA" in captured.out

    def test_optional_totals_appear_when_present(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        when(confirm_mod).typer_prompt(...).thenReturn("n")

        confirm_place(_basic_order_data_with_totals(), auto_yes=False)

        captured = capsys.readouterr()
        assert "totalFee" in captured.out
        assert "0.99" in captured.out
        assert "settleAmount" in captured.out
        assert "52.32" in captured.out

    def test_missing_optional_fields_omitted_gracefully(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        minimal: dict[str, object] = {"isin": "US0378331005", "exchange": "EDG"}
        when(confirm_mod).typer_prompt(...).thenReturn("n")

        confirm_place(minimal, auto_yes=False)

        captured = capsys.readouterr()
        assert "About to place:" in captured.out
        assert "US0378331005" in captured.out

    def test_legacy_direction_key_supported(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        data: dict[str, object] = {
            "direction": "BUY",
            "units": 3.0,
            "isin": "DE000",
            "exchange": "X",
        }
        when(confirm_mod).typer_prompt(...).thenReturn("n")

        confirm_place(data, auto_yes=False)

        captured = capsys.readouterr()
        assert "BUY" in captured.out
        assert "3.0" in captured.out

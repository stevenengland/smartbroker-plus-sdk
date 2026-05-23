"""Tests for the order confirm helper."""

import sys

import pytest
import typer
from mockito import when

import smartbroker_plus_sdk._cli._order_confirm as confirm_mod
from smartbroker_plus_sdk._cli._order_confirm import (
    ConfirmResult,
    confirm_modification,
    confirm_place,
)


def _stub_tty(is_tty: bool) -> None:
    when(sys.stdin).isatty().thenReturn(is_tty)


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
        _stub_tty(True)
        when(confirm_mod).typer_prompt(...).thenReturn("y")

        result = confirm_place(_basic_order_data(), auto_yes=False)

        assert result is True

    def test_uppercase_y_returns_true(self) -> None:
        _stub_tty(True)
        when(confirm_mod).typer_prompt(...).thenReturn("Y")

        result = confirm_place(_basic_order_data(), auto_yes=False)

        assert result is True

    def test_n_returns_false(self) -> None:
        _stub_tty(True)
        when(confirm_mod).typer_prompt(...).thenReturn("n")

        result = confirm_place(_basic_order_data(), auto_yes=False)

        assert result is False

    def test_empty_input_returns_false(self) -> None:
        _stub_tty(True)
        when(confirm_mod).typer_prompt(...).thenReturn("")

        result = confirm_place(_basic_order_data(), auto_yes=False)

        assert result is False


class TestSummaryContent:
    def test_basic_keys_appear_in_output(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _stub_tty(True)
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
        _stub_tty(True)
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
        _stub_tty(True)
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
        _stub_tty(True)
        when(confirm_mod).typer_prompt(...).thenReturn("n")

        confirm_place(minimal, auto_yes=False)

        captured = capsys.readouterr()
        assert "About to place:" in captured.out
        assert "US0378331005" in captured.out

    def test_exact_output_shape_with_totals(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _stub_tty(True)
        when(confirm_mod).typer_prompt(...).thenReturn("n")

        confirm_place(_basic_order_data_with_totals(), auto_yes=False)

        captured = capsys.readouterr()
        assert captured.out.startswith(
            "About to place: BUY 1.0 ISIN US0378331005 @ exchange EDG model MARKET"
        )
        assert "totalFee 0.99" in captured.out
        assert "totalTax 0.00" in captured.out
        assert "settleAmount 52.32" in captured.out


def _order_with_limit(
    order_id: int = 1234567, limit: float = 100.0
) -> dict[str, object]:
    return {
        "id": order_id,
        "limit": limit,
        "validity_type": "GOOD_FOR_THE_DAY",
    }


class TestConfirmModificationAutoYes:
    def test_auto_yes_returns_confirmed_without_prompting(self) -> None:
        when(typer).prompt(...).thenRaise(AssertionError("prompt must not be called"))
        result = confirm_modification(
            _order_with_limit(),
            {"limit": 105.0},
            auto_yes=True,
        )
        assert result == ConfirmResult.CONFIRMED


class TestConfirmModificationEmptyDiff:
    def test_empty_diff_returns_no_changes(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        when(typer).prompt(...).thenRaise(AssertionError("prompt must not be called"))
        result = confirm_modification(
            _order_with_limit(),
            {"limit": 100.0, "validity_type": "GOOD_FOR_THE_DAY"},
            auto_yes=False,
        )
        assert result == ConfirmResult.NO_CHANGES
        captured = capsys.readouterr()
        assert "no changes requested" in captured.out

    def test_empty_modification_values_returns_no_changes(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        when(typer).prompt(...).thenRaise(AssertionError("prompt must not be called"))
        result = confirm_modification(_order_with_limit(), {}, auto_yes=False)
        assert result == ConfirmResult.NO_CHANGES
        captured = capsys.readouterr()
        assert "no changes requested" in captured.out


class TestConfirmModificationDiff:
    def test_single_field_diff_exact_prompt_format(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _stub_tty(True)
        when(confirm_mod).typer_prompt(...).thenReturn("n")

        confirm_modification(
            _order_with_limit(order_id=1234567, limit=100),
            {"limit": 105},
            auto_yes=False,
        )

        captured = capsys.readouterr()
        assert "About to modify order 1234567: limit 100→105" in captured.out

    def test_multi_field_diff_comma_separated(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _stub_tty(True)
        when(confirm_mod).typer_prompt(...).thenReturn("n")

        confirm_modification(
            {"id": 42, "limit": 100, "stop_limit": 90},
            {"limit": 105, "stop_limit": 95},
            auto_yes=False,
        )

        captured = capsys.readouterr()
        assert "limit 100→105" in captured.out
        assert "stop_limit 90→95" in captured.out
        assert ", " in captured.out

    def test_unchanged_fields_omitted(self, capsys: pytest.CaptureFixture[str]) -> None:
        _stub_tty(True)
        when(confirm_mod).typer_prompt(...).thenReturn("n")

        confirm_modification(
            {"id": 1, "limit": 100, "validity_type": "GOOD_FOR_THE_DAY"},
            {"limit": 105, "validity_type": "GOOD_FOR_THE_DAY"},
            auto_yes=False,
        )

        captured = capsys.readouterr()
        assert "limit 100→105" in captured.out
        assert "validity_type" not in captured.out

    def test_y_answer_returns_confirmed(self) -> None:
        _stub_tty(True)
        when(confirm_mod).typer_prompt(...).thenReturn("y")

        result = confirm_modification(
            _order_with_limit(),
            {"limit": 105},
            auto_yes=False,
        )
        assert result == ConfirmResult.CONFIRMED

    def test_n_answer_returns_declined(self) -> None:
        _stub_tty(True)
        when(confirm_mod).typer_prompt(...).thenReturn("n")

        result = confirm_modification(
            _order_with_limit(),
            {"limit": 105},
            auto_yes=False,
        )
        assert result == ConfirmResult.DECLINED

    def test_empty_answer_returns_declined(self) -> None:
        _stub_tty(True)
        when(confirm_mod).typer_prompt(...).thenReturn("")

        result = confirm_modification(
            _order_with_limit(),
            {"limit": 105},
            auto_yes=False,
        )
        assert result == ConfirmResult.DECLINED

    def test_non_tty_returns_non_tty(self) -> None:
        _stub_tty(False)
        when(typer).prompt(...).thenRaise(AssertionError("prompt must not be called"))

        result = confirm_modification(
            _order_with_limit(),
            {"limit": 105},
            auto_yes=False,
        )
        assert result == ConfirmResult.NON_TTY


class TestConfirmModificationEnumFields:
    def test_enum_order_model_renders_bare_value(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        from smartbroker_plus_sdk._models._common import OrderModel

        _stub_tty(True)
        when(confirm_mod).typer_prompt(...).thenReturn("n")

        confirm_modification(
            {"id": 1, "model": OrderModel.LIMIT},
            {"model": OrderModel.MARKET},
            auto_yes=False,
        )

        captured = capsys.readouterr()
        assert "model LIMIT→MARKET" in captured.out
        assert "OrderModel" not in captured.out

    def test_enum_validity_type_renders_bare_value(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        from smartbroker_plus_sdk._models._common import ValidityType

        _stub_tty(True)
        when(confirm_mod).typer_prompt(...).thenReturn("n")

        confirm_modification(
            {"id": 1, "validity_type": ValidityType.GOOD_FOR_THE_DAY},
            {"validity_type": ValidityType.GOOD_TILL_CANCELLED},
            auto_yes=False,
        )

        captured = capsys.readouterr()
        assert "validity_type GOOD_FOR_THE_DAY→GOOD_TILL_CANCELLED" in captured.out
        assert "ValidityType" not in captured.out

    def test_enum_trailing_stop_type_renders_bare_value(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        from smartbroker_plus_sdk._models._common import TrailingStopType

        _stub_tty(True)
        when(confirm_mod).typer_prompt(...).thenReturn("n")

        confirm_modification(
            {"id": 1, "trailing_stop_type": TrailingStopType.PERCENTAGE},
            {"trailing_stop_type": TrailingStopType.ABSOLUTE},
            auto_yes=False,
        )

        captured = capsys.readouterr()
        assert "trailing_stop_type PERCENTAGE→ABSOLUTE" in captured.out
        assert "TrailingStopType" not in captured.out


class TestConfirmPlacePortfolioAndAccount:
    def test_env_sourced_portfolio_renders_env_annotation(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _stub_tty(True)
        when(confirm_mod).typer_prompt(...).thenReturn("n")

        confirm_place(
            _basic_order_data(),
            auto_yes=False,
            portfolio="8904485001",
            portfolio_from_env=True,
        )

        captured = capsys.readouterr()
        assert "Portfolio: 8904485001  [env: SMARTBROKER_PORTFOLIO]" in captured.out

    def test_flag_sourced_portfolio_renders_without_annotation(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _stub_tty(True)
        when(confirm_mod).typer_prompt(...).thenReturn("n")

        confirm_place(
            _basic_order_data(),
            auto_yes=False,
            portfolio="8904485001",
            portfolio_from_env=False,
        )

        captured = capsys.readouterr()
        assert "Portfolio: 8904485001" in captured.out
        assert "[env:" not in captured.out

    def test_account_renders_when_present_without_env_annotation(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _stub_tty(True)
        when(confirm_mod).typer_prompt(...).thenReturn("n")

        data = _basic_order_data()
        data["accountNumberForPayment"] = "67890"
        confirm_place(
            data,
            auto_yes=False,
            portfolio="8904485001",
            portfolio_from_env=False,
        )

        captured = capsys.readouterr()
        assert "Account: 67890" in captured.out
        assert "[env:" not in captured.out

    def test_account_omitted_when_payload_lacks_field(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _stub_tty(True)
        when(confirm_mod).typer_prompt(...).thenReturn("n")

        confirm_place(
            _basic_order_data(),
            auto_yes=False,
            portfolio="8904485001",
            portfolio_from_env=False,
        )

        captured = capsys.readouterr()
        assert "Account:" not in captured.out

    def test_portfolio_omitted_when_not_supplied(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _stub_tty(True)
        when(confirm_mod).typer_prompt(...).thenReturn("n")

        confirm_place(_basic_order_data(), auto_yes=False)

        captured = capsys.readouterr()
        assert "Portfolio:" not in captured.out

    def test_summary_renders_before_tty_short_circuit(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _stub_tty(False)
        when(typer).prompt(...).thenRaise(AssertionError("prompt must not be called"))

        result = confirm_place(
            _basic_order_data(),
            auto_yes=False,
            portfolio="8904485001",
            portfolio_from_env=True,
        )

        assert result is False
        captured = capsys.readouterr()
        assert "Portfolio: 8904485001  [env: SMARTBROKER_PORTFOLIO]" in captured.out


class TestConfirmModificationPortfolioAndAccount:
    def test_env_sourced_portfolio_renders_env_annotation(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _stub_tty(True)
        when(confirm_mod).typer_prompt(...).thenReturn("n")

        confirm_modification(
            _order_with_limit(),
            {"limit": 105},
            auto_yes=False,
            portfolio="8904485001",
            portfolio_from_env=True,
        )

        captured = capsys.readouterr()
        assert "Portfolio: 8904485001  [env: SMARTBROKER_PORTFOLIO]" in captured.out

    def test_flag_sourced_portfolio_renders_without_annotation(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _stub_tty(True)
        when(confirm_mod).typer_prompt(...).thenReturn("n")

        confirm_modification(
            _order_with_limit(),
            {"limit": 105},
            auto_yes=False,
            portfolio="8904485001",
            portfolio_from_env=False,
        )

        captured = capsys.readouterr()
        assert "Portfolio: 8904485001" in captured.out
        assert "[env:" not in captured.out

    def test_account_renders_when_present_without_env_annotation(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _stub_tty(True)
        when(confirm_mod).typer_prompt(...).thenReturn("n")

        order_data = _order_with_limit()
        order_data["account_number_for_payment"] = "67890"
        confirm_modification(
            order_data,
            {"limit": 105},
            auto_yes=False,
            portfolio="8904485001",
            portfolio_from_env=False,
        )

        captured = capsys.readouterr()
        assert "Account: 67890" in captured.out
        assert "[env:" not in captured.out

    def test_summary_renders_before_non_tty_short_circuit(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _stub_tty(False)
        when(typer).prompt(...).thenRaise(AssertionError("prompt must not be called"))

        result = confirm_modification(
            _order_with_limit(),
            {"limit": 105},
            auto_yes=False,
            portfolio="8904485001",
            portfolio_from_env=True,
        )

        assert result == ConfirmResult.NON_TTY
        captured = capsys.readouterr()
        assert "Portfolio: 8904485001  [env: SMARTBROKER_PORTFOLIO]" in captured.out

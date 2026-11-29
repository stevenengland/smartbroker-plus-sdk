"""The confirmation step of ``orders place``, ``orders realtime place`` and
``orders modification modify``, driven through ``sbplus``.

Each test observes what an operator sees — the summary or diff line, the
portfolio and account lines, the ``Proceed? [y/N]`` prompt — and whether the
order reached the broker afterwards.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

import pytest

from tests._captured_responses import (
    captured_response,
)
from tests._fake_broker import (
    B2B,
    FakeBroker,
    Route,
)
from tests.cli._harness import (
    CliResult,
    Sbplus,
)

_PORTFOLIO = "8904485001"
_ACCOUNT = "67890"
_PROMPT = "Proceed? [y/N]"
_ENV_ANNOTATION = "[env: SMARTBROKER_PORTFOLIO]"
_PLACE_BASIC = f"{B2B}/portfolios/{{portfolio}}/orders/create/basic"
_PLACE_REALTIME = f"{B2B}/portfolios/{{portfolio}}/orders/create/realtime"
_MODIFY = f"{B2B}/portfolios/{{portfolio}}/orders/{{order}}/modify"
_ORDER_ID = 7915715


def _write(tmp_path: Path, payload: dict[str, Any]) -> str:
    path = tmp_path / "payload.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return str(path)


def _basic_calc(**order_data: Any) -> dict[str, Any]:
    body: dict[str, Any] = captured_response("market/buy/POST_calculate.json")
    body["orderData"].update(order_data)
    return body


def _realtime_calc(**order_data: Any) -> dict[str, Any]:
    body: dict[str, Any] = captured_response("quote/sell/POST_calculate.json")
    body["orderData"].update(order_data)
    return body


def _place(
    sbplus: Sbplus, tmp_path: Path, calc: dict[str, Any], *argv: str, **kwargs: Any
) -> CliResult:
    return sbplus(
        "orders",
        "place",
        "--order-data-file",
        _write(tmp_path, calc),
        *argv,
        **kwargs,
    )


def _place_realtime(
    sbplus: Sbplus, tmp_path: Path, calc: dict[str, Any], *argv: str, **kwargs: Any
) -> CliResult:
    return sbplus(
        "orders",
        "realtime",
        "place",
        "--order-data-file",
        _write(tmp_path, calc),
        *argv,
        **kwargs,
    )


def _serve_place(broker: FakeBroker) -> Route:
    return broker.on(
        "POST", _PLACE_BASIC, json=captured_response("market/buy/POST_place.json")
    )


def _serve_place_realtime(broker: FakeBroker) -> Route:
    return broker.on(
        "POST", _PLACE_REALTIME, json=captured_response("quote/sell/POST_place.json")
    )


def _serve_modify(broker: FakeBroker) -> Route:
    return broker.on(
        "POST", _MODIFY, json=captured_response("limit/sell/POST_modify.json")
    )


def _modify_request(
    modification_values: dict[str, Any], **order_data: Any
) -> dict[str, Any]:
    properties = captured_response("limit/sell/GET_modification-properties.json")
    calculated = captured_response("limit/sell/POST_calculate_modification.json")
    order = properties["orderData"]
    order.update(order_data)
    return {
        "order_data": order,
        "calculated": calculated["modificationValues"],
        "modification_values": modification_values,
    }


def _modify(
    sbplus: Sbplus, tmp_path: Path, request: dict[str, Any], *argv: str, **kwargs: Any
) -> CliResult:
    return sbplus(
        "orders",
        "modification",
        "modify",
        str(_ORDER_ID),
        "--order-data-file",
        _write(tmp_path, request),
        *argv,
        **kwargs,
    )


def _flag(*argv: str) -> tuple[str, ...]:
    return ("--portfolio", _PORTFOLIO, *argv)


class TestPromptRendering:
    @pytest.mark.parametrize(
        ("run", "calc"),
        [
            pytest.param(_place, _basic_calc, id="place"),
            pytest.param(_place_realtime, _realtime_calc, id="realtime-place"),
            pytest.param(
                _modify, lambda: _modify_request({"limit": 62.46}), id="modify"
            ),
        ],
    )
    def test_the_prompt_shows_no_empty_default(
        self,
        sbplus: Sbplus,
        tmp_path: Path,
        run: Callable[..., CliResult],
        calc: Callable[[], dict[str, Any]],
    ) -> None:
        result = run(sbplus, tmp_path, calc(), *_flag(), tty=True, input="n\n")

        assert f"{_PROMPT}: " in result.stdout
        assert "[]" not in result.stdout


class TestPlaceAutoYes:
    def test_yes_places_without_summary_or_prompt(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        route = _serve_place(serve)

        result = _place(sbplus, tmp_path, _basic_calc(), *_flag("--yes"), tty=True)

        assert result.exit_code == 0, result.output
        assert "About to place" not in result.stdout
        assert _PROMPT not in result.stdout
        assert route.hits == 1


class TestPlaceAnswer:
    @pytest.mark.parametrize("answer", ["y", "Y"])
    def test_yes_answer_places_the_order(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path, answer: str
    ) -> None:
        route = _serve_place(serve)

        result = _place(
            sbplus, tmp_path, _basic_calc(), *_flag(), tty=True, input=f"{answer}\n"
        )

        assert result.exit_code == 0, result.output
        assert _PROMPT in result.stdout
        assert route.hits == 1

    @pytest.mark.parametrize("answer", ["n", ""], ids=["n", "empty"])
    def test_other_answer_aborts_without_placing(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path, answer: str
    ) -> None:
        route = _serve_place(serve)

        result = _place(
            sbplus, tmp_path, _basic_calc(), *_flag(), tty=True, input=f"{answer}\n"
        )

        assert result.exit_code == 0, result.output
        assert "aborted by user" in result.stdout
        assert route.hits == 0


class TestPlaceSummary:
    def test_exact_summary_shape_with_totals(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        _serve_place(serve)
        calc = _basic_calc(totalFee="0.99", totalTax="0.00", settleAmount="52.32")

        result = _place(sbplus, tmp_path, calc, *_flag(), tty=True, input="n\n")

        assert (
            "About to place: BUY 1.0 ISIN DE0007100000 @ exchange GETTEX model MARKET"
            " totalFee 0.99, totalTax 0.00, settleAmount 52.32\n"
        ) in result.stdout

    def test_realtime_summary_names_the_realtime_keys(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        _serve_place_realtime(serve)
        calc = _realtime_calc(transactionDirection="SELL", numbers=2.5)

        result = _place_realtime(
            sbplus, tmp_path, calc, *_flag(), tty=True, input="n\n"
        )

        assert "About to place: SELL 2.5 ISIN DE0007100000 @ exchange GETTEX" in (
            result.stdout
        )
        assert "model" not in result.stdout

    def test_summary_without_totals_or_order_type_omits_them(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        route = _serve_place_realtime(serve)
        minimal = {"orderData": {"isin": "US0378331005", "exchange": "EDG"}}

        result = _place_realtime(
            sbplus, tmp_path, minimal, *_flag(), tty=True, input="n\n"
        )

        assert result.exit_code == 0, result.output
        assert "About to place: ISIN US0378331005 @ exchange EDG\n" in result.stdout
        assert "Account:" not in result.stdout
        assert route.hits == 0

    def test_non_tty_shows_summary_then_aborts_without_prompting(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        route = _serve_place(serve)

        result = _place(
            sbplus,
            tmp_path,
            _basic_calc(),
            env={"SMARTBROKER_PORTFOLIO": _PORTFOLIO},
        )

        assert result.exit_code == 0, result.output
        assert f"Portfolio: {_PORTFOLIO}  {_ENV_ANNOTATION}" in result.stdout
        assert "About to place: BUY" in result.stdout
        assert _PROMPT not in result.stdout
        assert "aborted by user" in result.stdout
        assert route.hits == 0


class TestPlacePortfolioAndAccount:
    def test_env_sourced_portfolio_renders_env_annotation(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        _serve_place(serve)

        result = _place(
            sbplus,
            tmp_path,
            _basic_calc(),
            tty=True,
            input="n\n",
            env={"SMARTBROKER_PORTFOLIO": _PORTFOLIO},
        )

        assert f"Portfolio: {_PORTFOLIO}  {_ENV_ANNOTATION}" in result.stdout

    def test_flag_sourced_portfolio_renders_without_annotation(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        _serve_place(serve)

        result = _place(
            sbplus, tmp_path, _basic_calc(), *_flag(), tty=True, input="n\n"
        )

        assert f"Portfolio: {_PORTFOLIO}\n" in result.stdout
        assert "[env:" not in result.stdout

    def test_account_renders_without_env_annotation(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        _serve_place(serve)
        calc = _basic_calc(accountNumberForPayment=_ACCOUNT)

        result = _place(sbplus, tmp_path, calc, *_flag(), tty=True, input="n\n")

        assert f"Account: {_ACCOUNT}\n" in result.stdout
        assert "[env:" not in result.stdout

    def test_portfolio_and_account_precede_the_summary(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        _serve_place(serve)
        calc = _basic_calc(accountNumberForPayment=_ACCOUNT)

        result = _place(sbplus, tmp_path, calc, *_flag(), tty=True, input="n\n")

        lines = result.stdout.splitlines()
        assert lines[:2] == [f"Portfolio: {_PORTFOLIO}", f"Account: {_ACCOUNT}"]
        assert lines[2].startswith("About to place:")


class TestModifyAutoYes:
    def test_yes_modifies_without_diff_or_prompt(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        route = _serve_modify(serve)

        result = _modify(
            sbplus,
            tmp_path,
            _modify_request({"limit": 62.46}),
            *_flag("--yes"),
            tty=True,
        )

        assert result.exit_code == 0, result.output
        assert "About to modify" not in result.stdout
        assert _PROMPT not in result.stdout
        assert route.hits == 1


class TestModifyEmptyDiff:
    @pytest.mark.parametrize(
        "modification_values",
        [{"limit": 62.45, "validityType": "GOOD_FOR_THE_DAY"}, {}],
        ids=["unchanged", "empty"],
    )
    def test_no_diff_aborts_without_prompting(
        self,
        sbplus: Sbplus,
        serve: FakeBroker,
        tmp_path: Path,
        modification_values: dict[str, Any],
    ) -> None:
        route = _serve_modify(serve)

        result = _modify(
            sbplus,
            tmp_path,
            _modify_request(modification_values),
            *_flag(),
            tty=True,
        )

        assert result.exit_code == 0, result.output
        assert result.stdout == "no changes requested\n"
        assert route.hits == 0


class TestModifyDiff:
    def test_single_field_diff_exact_line(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        _serve_modify(serve)

        result = _modify(
            sbplus,
            tmp_path,
            _modify_request({"limit": 62.46}),
            *_flag(),
            tty=True,
            input="n\n",
        )

        assert f"About to modify order {_ORDER_ID}: limit 62.45→62.46\n" in (
            result.stdout
        )

    def test_multi_field_diff_is_comma_separated(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        _serve_modify(serve)
        request = _modify_request({"limit": 62.46, "stopLimit": 95.0}, stopLimit=90.0)

        result = _modify(sbplus, tmp_path, request, *_flag(), tty=True, input="n\n")

        assert "limit 62.45→62.46, stop_limit 90.0→95.0" in result.stdout

    def test_unchanged_fields_are_omitted(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        _serve_modify(serve)
        request = _modify_request({"limit": 62.46, "validityType": "GOOD_FOR_THE_DAY"})

        result = _modify(sbplus, tmp_path, request, *_flag(), tty=True, input="n\n")

        assert "limit 62.45→62.46" in result.stdout
        assert "validity_type" not in result.stdout

    def test_yes_answer_modifies_the_order(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        route = _serve_modify(serve)

        result = _modify(
            sbplus,
            tmp_path,
            _modify_request({"limit": 62.46}),
            *_flag(),
            tty=True,
            input="y\n",
        )

        assert result.exit_code == 0, result.output
        assert _PROMPT in result.stdout
        assert route.hits == 1

    @pytest.mark.parametrize("answer", ["n", ""], ids=["n", "empty"])
    def test_other_answer_declines(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path, answer: str
    ) -> None:
        route = _serve_modify(serve)

        result = _modify(
            sbplus,
            tmp_path,
            _modify_request({"limit": 62.46}),
            *_flag(),
            tty=True,
            input=f"{answer}\n",
        )

        assert result.exit_code == 0, result.output
        assert "aborted by user" in result.stdout
        assert route.hits == 0

    def test_non_tty_shows_diff_then_points_at_yes(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        route = _serve_modify(serve)

        result = _modify(
            sbplus,
            tmp_path,
            _modify_request({"limit": 62.46}),
            env={"SMARTBROKER_PORTFOLIO": _PORTFOLIO},
        )

        assert result.exit_code == 0, result.output
        assert f"Portfolio: {_PORTFOLIO}  {_ENV_ANNOTATION}" in result.stdout
        assert "About to modify order" in result.stdout
        assert _PROMPT not in result.stdout
        assert "pass --yes to modify in a non-interactive context" in result.stdout
        assert route.hits == 0


class TestModifyDiffEnumFields:
    @pytest.mark.parametrize(
        ("current", "requested", "shown"),
        [
            ({}, {"model": "MARKET"}, "model LIMIT→MARKET"),
            (
                {},
                {"validityType": "GOOD_TILL_CANCELLED"},
                "validity_type GOOD_FOR_THE_DAY→GOOD_TILL_CANCELLED",
            ),
            (
                {"trailingStopType": "PERCENTAGE"},
                {"trailingStopType": "ABSOLUTE"},
                "trailing_stop_type PERCENTAGE→ABSOLUTE",
            ),
        ],
        ids=["model", "validity_type", "trailing_stop_type"],
    )
    def test_enum_renders_its_bare_value(
        self,
        sbplus: Sbplus,
        serve: FakeBroker,
        tmp_path: Path,
        current: dict[str, Any],
        requested: dict[str, Any],
        shown: str,
    ) -> None:
        _serve_modify(serve)
        request = _modify_request(requested, **current)

        result = _modify(sbplus, tmp_path, request, *_flag(), tty=True, input="n\n")

        assert shown in result.stdout
        for enum_class in ("OrderModel", "ValidityType", "TrailingStopType"):
            assert enum_class not in result.stdout


class TestModifyPortfolio:
    def test_env_sourced_portfolio_renders_env_annotation(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        _serve_modify(serve)

        result = _modify(
            sbplus,
            tmp_path,
            _modify_request({"limit": 62.46}),
            tty=True,
            input="n\n",
            env={"SMARTBROKER_PORTFOLIO": _PORTFOLIO},
        )

        assert f"Portfolio: {_PORTFOLIO}  {_ENV_ANNOTATION}" in result.stdout

    def test_flag_sourced_portfolio_renders_without_annotation_or_account(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        _serve_modify(serve)

        result = _modify(
            sbplus,
            tmp_path,
            _modify_request({"limit": 62.46}),
            *_flag(),
            tty=True,
            input="n\n",
        )

        lines = result.stdout.splitlines()
        assert lines[0] == f"Portfolio: {_PORTFOLIO}"
        assert lines[1].startswith("About to modify order")
        assert "[env:" not in result.stdout
        assert "Account:" not in result.stdout

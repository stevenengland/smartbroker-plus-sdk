"""Tests for the `orders modification` CLI sub-app."""

import json
from io import StringIO
from typing import Any

import pytest
import smartbroker_plus_sdk._cli._output as _output_mod
from mockito import when
from rich.console import Console

from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._output import render_list
from smartbroker_plus_sdk._cli._output_format import OutputFormat
from smartbroker_plus_sdk import (
    AssetQuotation,
    InstrumentType,
    OrderDirection,
    OrderModel,
    OrderState,
    ValidityType,
)
from smartbroker_plus_sdk import (
    ModificationCalculationRequest,
    ModificationCapabilities,
    ModificationHistoryEntry,
    ModificationProperties,
)
from smartbroker_plus_sdk import CalculatedOrder, CalculationResponse, Order
from tests.cli._help_assertions import (  # private-import-allow: test-suite-internal helper
    assert_help_documents,
)


def _make_order_stub() -> Order:
    return Order.model_validate(
        {
            "id": 1,
            "number": "ORD0001",
            "isin": "DE0001234567",
            "assetName": "Test",
            "assetQuotation": AssetQuotation.UNIT,
            "instrumentType": InstrumentType.SHARE,
            "direction": OrderDirection.BUY,
            "exchange": "XETRA",
            "units": 1.0,
            "model": OrderModel.MARKET,
            "status": OrderState.OPEN,
            "validityType": ValidityType.GOOD_FOR_THE_DAY,
            "isCancellable": False,
            "isModifiable": True,
            "creationDateTime": "2024-01-01T10:00:00Z",
            "tradeCurrency": "EUR",
        }
    )


def _make_calculated_order() -> CalculatedOrder:
    return CalculationResponse.model_validate(
        {
            "orderData": {
                "orderType": "MARKET",
                "buyingPower": "10000.00",
                "isin": "DE0001234567",
                "securityIdentifier": "DE0001234567",
                "depotNumber": "12345",
                "accountNumberForPayment": "67890",
                "exchange": "XETRA",
                "transactionDirection": "BUY",
                "exanteRequestid": "req-001",
                "validity": "GOOD_FOR_THE_DAY",
                "quotation": "UNIT",
                "custodyCountry": "DE",
                "tradeCurrency": "EUR",
                "numbers": 1.0,
                "totalFee": "0.99",
                "totalTax": "0.00",
                "settleAmount": "52.32",
                "accountBalance": "5000.00",
                "lastPrice": "105.00",
            },
            "fees": [],
        }
    ).order_data


def _make_props() -> ModificationProperties:
    caps = ModificationCapabilities.model_validate(
        {
            "canChangeModel": True,
            "canChangeLimit": False,
            "canChangeStopLimit": False,
            "canChangeTrailingStop": True,
            "canChangeValidity": True,
        }
    )
    return ModificationProperties.model_validate(
        {
            "orderData": _make_order_stub().model_dump(by_alias=True),
            "currentValues": {},
            "capabilities": caps.model_dump(by_alias=True),
        }
    )


def _make_history_entry() -> ModificationHistoryEntry:
    return ModificationHistoryEntry.model_validate(
        {
            "id": 10,
            "requestNumber": "REQ-001",
            "createdOn": "2024-01-01T10:00:00Z",
            "modifiedOn": "2024-01-01T11:00:00Z",
            "model": "LIMIT",
            "limit": 100.0,
            "stopLimit": 90.0,
            "validityType": "GOOD_FOR_THE_DAY",
        }
    )


class _FakeHistory:
    def __init__(self, entries: list[ModificationHistoryEntry]) -> None:
        self.modification_history = entries


class _FakeOrderModificationsRead:
    def __init__(
        self,
        *,
        props: ModificationProperties | None = None,
        history_entries: list[ModificationHistoryEntry] | None = None,
    ) -> None:
        self._props = props
        self._history_entries = history_entries or []
        self.last_portfolio_id: str | None = None
        self.last_order_id: str | None = None

    def get_modification_properties(
        self, portfolio_id: str, order_id: str
    ) -> ModificationProperties:
        self.last_portfolio_id = portfolio_id
        self.last_order_id = order_id
        assert self._props is not None
        return self._props

    def get_modification_history(
        self, portfolio_id: str, order_id: str
    ) -> _FakeHistory:
        self.last_portfolio_id = portfolio_id
        self.last_order_id = order_id
        return _FakeHistory(self._history_entries)


class _FakeClient:
    def __init__(self, order_modifications: Any) -> None:
        self.order_modifications = order_modifications


def test_orders_modification_help_lists_all_subcommands(runner: Any) -> None:
    result = runner.invoke(app, ["orders", "modification", "--help"])
    assert result.exit_code == 0
    for subcmd in ("properties", "history", "calculate", "modify"):
        assert subcmd in result.output


def test_orders_modification_properties_help_text(runner: Any) -> None:
    result = runner.invoke(app, ["orders", "modification", "properties", "--help"])
    assert result.exit_code == 0
    assert "--portfolio" in result.output
    assert_help_documents(result.output, "ORDER_ID")
    assert "Order ID." in result.output


def test_orders_modification_history_help_text(runner: Any) -> None:
    result = runner.invoke(app, ["orders", "modification", "history", "--help"])
    assert result.exit_code == 0
    assert "--portfolio" in result.output
    assert_help_documents(result.output, "ORDER_NUMBER")
    assert "Order number." in result.output


def test_orders_modification_properties_renders_via_render_detail(
    runner: Any,
) -> None:
    import smartbroker_plus_sdk._cli._orders_modification_cmd as mod

    fake_resource = _FakeOrderModificationsRead(props=_make_props())
    fake_client = _FakeClient(fake_resource)
    when(mod).make_client(...).thenReturn(fake_client)

    result = runner.invoke(
        app,
        [
            "orders",
            "modification",
            "properties",
            "1234567",
            "--portfolio",
            "P1",
        ],
    )

    assert result.exit_code == 0
    assert fake_resource.last_portfolio_id == "P1"
    assert fake_resource.last_order_id == "1234567"


def test_orders_modification_history_renders_via_render_list(runner: Any) -> None:
    import smartbroker_plus_sdk._cli._orders_modification_cmd as mod

    fake_resource = _FakeOrderModificationsRead(history_entries=[_make_history_entry()])
    fake_client = _FakeClient(fake_resource)
    when(mod).make_client(...).thenReturn(fake_client)

    result = runner.invoke(
        app,
        ["orders", "modification", "history", "1234567", "--portfolio", "P1"],
    )

    assert result.exit_code == 0
    assert fake_resource.last_portfolio_id == "P1"
    assert fake_resource.last_order_id == "1234567"


def _render_wide(view: Any, rows: list[Any]) -> str:
    buf = StringIO()
    orig = _output_mod._console
    _output_mod._console = Console(
        file=buf, width=300, no_color=True, force_terminal=False, legacy_windows=False
    )
    try:
        cli_ctx = CliContext(output_format=OutputFormat.WIDE)
        render_list(cli_ctx, rows, total=len(rows), view=view)
        return buf.getvalue()
    finally:
        _output_mod._console = orig


def test_orders_modification_props_view_columns() -> None:
    from smartbroker_plus_sdk._cli._orders_modification_cmd import PROPS_VIEW

    output = _render_wide(PROPS_VIEW, [_make_props()])
    for header in (
        "Order ID",
        "Can Change Limit",
        "Can Change Stop Limit",
        "Can Change Model",
        "Can Change Trailing Stop",
        "Can Change Validity Datetime",
    ):
        assert header in output, f"Missing header: {header!r}"


def test_orders_modification_history_view_columns() -> None:
    from smartbroker_plus_sdk._cli._orders_modification_cmd import HISTORY_VIEW

    output = _render_wide(HISTORY_VIEW, [_make_history_entry()])
    for header in (
        "ID",
        "Status",
        "Created",
        "Model",
        "Limit",
        "Stop Limit",
        "Validity Type",
        "Request Number",
    ):
        assert header in output, f"Missing header: {header!r}"


def _calc_request_json() -> dict[str, Any]:
    return {
        "order_data": _make_order_stub().model_dump(by_alias=True),
        "limit": 105.0,
    }


class _FakeOrderModificationsCalc:
    def __init__(self, response: Any) -> None:
        self._response = response
        self.last_portfolio_id: str | None = None
        self.last_order_id: str | None = None
        self.last_request: ModificationCalculationRequest | None = None

    def calculate_modification(
        self,
        portfolio_id: str,
        order_id: str,
        request: ModificationCalculationRequest,
    ) -> Any:
        self.last_portfolio_id = portfolio_id
        self.last_order_id = order_id
        self.last_request = request
        return self._response


class TestCalculateModification:
    def test_help_lists_order_data_file_flag(self, runner: Any) -> None:
        result = runner.invoke(app, ["orders", "modification", "calculate", "--help"])
        assert result.exit_code == 0
        assert "--order-data-file" in result.output

    def test_happy_path_renders_json(self, runner: Any, tmp_path: Any) -> None:
        import smartbroker_plus_sdk._cli._orders_modification_cmd as mod

        calc_file = tmp_path / "calc.json"
        calc_file.write_text(json.dumps(_calc_request_json()))

        fake_resource = _FakeOrderModificationsCalc(_make_calculated_order())
        fake_client = _FakeClient(fake_resource)
        when(mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "modification",
                "calculate",
                "1234567",
                "--portfolio",
                "P1",
                "--order-data-file",
                str(calc_file),
            ],
        )

        assert result.exit_code == 0
        assert fake_resource.last_portfolio_id == "P1"
        assert fake_resource.last_order_id == "1234567"
        assert fake_resource.last_request is not None
        assert fake_resource.last_request.limit == pytest.approx(105.0)

    def test_stdin_input_behaves_like_file(self, runner: Any) -> None:
        import smartbroker_plus_sdk._cli._orders_modification_cmd as mod

        fake_resource = _FakeOrderModificationsCalc(_make_calculated_order())
        fake_client = _FakeClient(fake_resource)
        when(mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "modification",
                "calculate",
                "1234567",
                "--portfolio",
                "P1",
                "--order-data-file",
                "-",
            ],
            input=json.dumps(_calc_request_json()),
        )

        assert result.exit_code == 0
        assert fake_resource.last_request is not None
        assert fake_resource.last_request.limit == pytest.approx(105.0)

    def test_malformed_input_rejected(self, runner: Any, tmp_path: Any) -> None:
        bad_file = tmp_path / "bad.json"
        bad_file.write_text(json.dumps({"unknown": "shape"}))

        result = runner.invoke(
            app,
            [
                "orders",
                "modification",
                "calculate",
                "1234567",
                "--portfolio",
                "P1",
                "--order-data-file",
                str(bad_file),
            ],
        )

        assert result.exit_code != 0


def _modify_request_json() -> dict[str, Any]:
    order_data = _make_order_stub().model_dump(by_alias=True)
    order_data["limit"] = 100.0
    return {
        "order_data": order_data,
        "calculated": {
            "limit": 105.0,
            "exanteRequestid": "exante-1",
        },
        "modification_values": {
            "limit": 105.0,
        },
    }


def _make_modified_order() -> Order:
    return Order.model_validate(
        {
            "id": 1234567,
            "number": "ORD9999",
            "isin": "DE0001234567",
            "assetName": "Test",
            "assetQuotation": AssetQuotation.UNIT,
            "instrumentType": InstrumentType.SHARE,
            "direction": OrderDirection.BUY,
            "exchange": "XETRA",
            "units": 1.0,
            "model": OrderModel.LIMIT,
            "status": OrderState.OPEN,
            "validityType": ValidityType.GOOD_FOR_THE_DAY,
            "limit": 105.0,
            "isCancellable": True,
            "isModifiable": True,
            "creationDateTime": "2024-01-01T10:00:00Z",
            "tradeCurrency": "EUR",
        }
    )


class _FakeOrderModificationsModify:
    def __init__(self, result: Order) -> None:
        self._result = result
        self.last_portfolio_id: str | None = None
        self.last_order_id: str | None = None
        self.last_request: Any = None
        self.call_count = 0

    def modify_order(self, portfolio_id: str, order_id: str, request: Any) -> Order:
        self.last_portfolio_id = portfolio_id
        self.last_order_id = order_id
        self.last_request = request
        self.call_count += 1
        return self._result


class TestModifyOrder:
    def test_help_lists_flags(self, runner: Any) -> None:
        result = runner.invoke(app, ["orders", "modification", "modify", "--help"])
        assert result.exit_code == 0
        assert "--order-data-file" in result.output
        assert "--yes" in result.output
        assert "--2fa-token" in result.output

    def test_tracer_yes_with_cached_2fa_renders_order_json(
        self, runner: Any, tmp_path: Any
    ) -> None:
        import smartbroker_plus_sdk._cli._orders_modification_cmd as mod

        modify_file = tmp_path / "modify.json"
        modify_file.write_text(json.dumps(_modify_request_json()))

        fake_resource = _FakeOrderModificationsModify(_make_modified_order())
        fake_client = _FakeClient(fake_resource)

        when(mod).resolve_two_factor_source(...).thenReturn(lambda _: "tok-cached")
        when(mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "-o",
                "table",
                "orders",
                "modification",
                "modify",
                "1234567",
                "--portfolio",
                "P1",
                "--order-data-file",
                str(modify_file),
                "--yes",
            ],
        )

        assert result.exit_code == 0
        assert fake_resource.call_count == 1
        assert fake_resource.last_portfolio_id == "P1"
        assert fake_resource.last_order_id == "1234567"
        assert fake_resource.last_request is not None
        assert fake_resource.last_request.modification_values.limit == pytest.approx(
            105.0
        )
        assert "ISIN" in result.output

    def test_stdin_input_behaves_like_file(self, runner: Any) -> None:
        import smartbroker_plus_sdk._cli._orders_modification_cmd as mod

        fake_resource = _FakeOrderModificationsModify(_make_modified_order())
        fake_client = _FakeClient(fake_resource)

        when(mod).resolve_two_factor_source(...).thenReturn(lambda _: "tok-cached")
        when(mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "modification",
                "modify",
                "1234567",
                "--portfolio",
                "P1",
                "--order-data-file",
                "-",
                "--yes",
            ],
            input=json.dumps(_modify_request_json()),
        )

        assert result.exit_code == 0
        assert fake_resource.call_count == 1

    def test_2fa_token_override_passed_to_resolver(
        self, runner: Any, tmp_path: Any
    ) -> None:
        import smartbroker_plus_sdk._cli._orders_modification_cmd as mod
        from mockito import verify

        modify_file = tmp_path / "modify.json"
        modify_file.write_text(json.dumps(_modify_request_json()))

        fake_resource = _FakeOrderModificationsModify(_make_modified_order())
        fake_client = _FakeClient(fake_resource)

        when(mod).resolve_two_factor_source(...).thenReturn(lambda _: "explicit-id")
        when(mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "modification",
                "modify",
                "1234567",
                "--portfolio",
                "P1",
                "--order-data-file",
                str(modify_file),
                "--yes",
                "--2fa-token",
                "explicit-id",
            ],
        )

        assert result.exit_code == 0
        verify(mod).resolve_two_factor_source(...)

    def test_n_answer_aborts_without_modifying(
        self, runner: Any, tmp_path: Any
    ) -> None:
        import smartbroker_plus_sdk._cli._orders_modification_cmd as mod
        from smartbroker_plus_sdk._cli._order_confirm import ConfirmResult

        modify_file = tmp_path / "modify.json"
        modify_file.write_text(json.dumps(_modify_request_json()))

        fake_resource = _FakeOrderModificationsModify(_make_modified_order())
        fake_client = _FakeClient(fake_resource)

        when(mod).resolve_two_factor_source(...).thenReturn(lambda _: "tok-cached")
        when(mod).make_client(...).thenReturn(fake_client)
        when(mod).confirm_modification(...).thenReturn(ConfirmResult.DECLINED)

        result = runner.invoke(
            app,
            [
                "orders",
                "modification",
                "modify",
                "1234567",
                "--portfolio",
                "P1",
                "--order-data-file",
                str(modify_file),
            ],
        )

        assert result.exit_code == 0
        assert fake_resource.call_count == 0
        assert "aborted by user" in result.output

    def test_non_tty_prints_pointer_message(self, runner: Any, tmp_path: Any) -> None:
        import smartbroker_plus_sdk._cli._orders_modification_cmd as mod

        modify_file = tmp_path / "modify.json"
        modify_file.write_text(json.dumps(_modify_request_json()))

        fake_resource = _FakeOrderModificationsModify(_make_modified_order())
        fake_client = _FakeClient(fake_resource)

        when(mod).resolve_two_factor_source(...).thenReturn(lambda _: "tok-cached")
        when(mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "modification",
                "modify",
                "1234567",
                "--portfolio",
                "P1",
                "--order-data-file",
                str(modify_file),
            ],
        )

        assert result.exit_code == 0
        assert fake_resource.call_count == 0
        assert "--yes" in result.output

    def test_empty_diff_aborts_without_modifying(
        self, runner: Any, tmp_path: Any
    ) -> None:
        import smartbroker_plus_sdk._cli._orders_modification_cmd as mod

        no_diff_payload = _modify_request_json()
        no_diff_payload["modification_values"] = {"limit": 100.0}
        modify_file = tmp_path / "modify.json"
        modify_file.write_text(json.dumps(no_diff_payload))

        fake_resource = _FakeOrderModificationsModify(_make_modified_order())
        fake_client = _FakeClient(fake_resource)

        when(mod).resolve_two_factor_source(...).thenReturn(lambda _: "tok-cached")
        when(mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "modification",
                "modify",
                "1234567",
                "--portfolio",
                "P1",
                "--order-data-file",
                str(modify_file),
            ],
        )

        assert result.exit_code == 0
        assert fake_resource.call_count == 0
        assert "no changes requested" in result.output

    def test_missing_2fa_exits_with_pointer_message(
        self, runner: Any, tmp_path: Any
    ) -> None:
        import smartbroker_plus_sdk._cli._orders_modification_cmd as mod
        from smartbroker_plus_sdk._cli._not_configured_error import NotConfiguredError
        from smartbroker_plus_sdk._cli._two_factor_resolver import (
            TWO_FACTOR_MISSING_POINTER,
        )

        modify_file = tmp_path / "modify.json"
        modify_file.write_text(json.dumps(_modify_request_json()))

        when(mod).resolve_two_factor_source(...).thenRaise(
            NotConfiguredError(TWO_FACTOR_MISSING_POINTER)
        )

        result = runner.invoke(
            app,
            [
                "orders",
                "modification",
                "modify",
                "1234567",
                "--portfolio",
                "P1",
                "--order-data-file",
                str(modify_file),
                "--yes",
            ],
        )

        assert result.exit_code == 2

    def test_malformed_input_rejected(self, runner: Any, tmp_path: Any) -> None:
        import smartbroker_plus_sdk._cli._orders_modification_cmd as mod

        bad_file = tmp_path / "bad.json"
        bad_file.write_text(json.dumps({"not_a_modify_request": True}))

        when(mod).resolve_two_factor_source(...).thenReturn(lambda _: "tok-cached")

        result = runner.invoke(
            app,
            [
                "orders",
                "modification",
                "modify",
                "1234567",
                "--portfolio",
                "P1",
                "--order-data-file",
                str(bad_file),
                "--yes",
            ],
        )

        assert result.exit_code != 0

    def test_vendor_4xx_surfaces_through_error_handler(
        self, runner: Any, tmp_path: Any
    ) -> None:
        import smartbroker_plus_sdk._cli._orders_modification_cmd as mod
        from smartbroker_plus_sdk import ValidationError

        modify_file = tmp_path / "modify.json"
        modify_file.write_text(json.dumps(_modify_request_json()))

        fake_resource = _FakeOrderModificationsModify(_make_modified_order())
        when(fake_resource).modify_order(...).thenRaise(
            ValidationError("ORDER_REJECTED: order rejected by vendor")
        )
        fake_client = _FakeClient(fake_resource)

        when(mod).resolve_two_factor_source(...).thenReturn(lambda _: "tok-cached")
        when(mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "modification",
                "modify",
                "1234567",
                "--portfolio",
                "P1",
                "--order-data-file",
                str(modify_file),
                "--yes",
            ],
        )

        assert result.exit_code != 0


class TestOrdersModificationPortfolioEnvSupport:
    def test_properties_help_advertises_portfolio_env_var(self, runner: Any) -> None:
        result = runner.invoke(app, ["orders", "modification", "properties", "--help"])
        assert result.exit_code == 0
        assert "SMARTBROKER_PORTFOLIO" in result.output

    def test_properties_env_supplies_portfolio_when_flag_absent(
        self, runner: Any, monkeypatch: Any
    ) -> None:
        import smartbroker_plus_sdk._cli._orders_modification_cmd as mod

        monkeypatch.setenv("SMARTBROKER_PORTFOLIO", "P-ENV")
        fake_resource = _FakeOrderModificationsRead(props=_make_props())
        fake_client = _FakeClient(fake_resource)
        when(mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            ["orders", "modification", "properties", "1234567"],
        )

        assert result.exit_code == 0, result.output + result.stderr
        assert fake_resource.last_portfolio_id == "P-ENV"

    def test_properties_explicit_flag_overrides_env(
        self, runner: Any, monkeypatch: Any
    ) -> None:
        import smartbroker_plus_sdk._cli._orders_modification_cmd as mod

        monkeypatch.setenv("SMARTBROKER_PORTFOLIO", "P-ENV")
        fake_resource = _FakeOrderModificationsRead(props=_make_props())
        fake_client = _FakeClient(fake_resource)
        when(mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "modification",
                "properties",
                "1234567",
                "--portfolio",
                "P-FLAG",
            ],
        )

        assert result.exit_code == 0, result.output + result.stderr
        assert fake_resource.last_portfolio_id == "P-FLAG"

    def test_properties_rejects_legacy_positional_portfolio_argument(
        self, runner: Any
    ) -> None:
        import smartbroker_plus_sdk._cli._orders_modification_cmd as mod

        fake_resource = _FakeOrderModificationsRead(props=_make_props())
        fake_client = _FakeClient(fake_resource)
        when(mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app, ["orders", "modification", "properties", "P1", "1234567"]
        )

        assert result.exit_code != 0


class TestModifyConfirmPromptPortfolioRendering:
    """Modify prompt surfaces the resolved portfolio (and env source)."""

    def test_env_sourced_portfolio_annotated_in_confirm_prompt(
        self, runner: Any, tmp_path: Any, monkeypatch: Any
    ) -> None:
        import smartbroker_plus_sdk._cli._orders_modification_cmd as mod

        modify_file = tmp_path / "modify.json"
        modify_file.write_text(json.dumps(_modify_request_json()))
        monkeypatch.setenv("SMARTBROKER_PORTFOLIO", "P-ENV")

        fake_resource = _FakeOrderModificationsModify(_make_modified_order())
        fake_client = _FakeClient(fake_resource)

        when(mod).resolve_two_factor_source(...).thenReturn(lambda _: "tok-cached")
        when(mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "modification",
                "modify",
                "1234567",
                "--order-data-file",
                str(modify_file),
            ],
        )

        assert result.exit_code == 0, result.output + result.stderr
        assert "Portfolio: P-ENV  [env: SMARTBROKER_PORTFOLIO]" in result.output
        assert fake_resource.call_count == 0

    def test_flag_sourced_portfolio_renders_without_annotation(
        self, runner: Any, tmp_path: Any
    ) -> None:
        import smartbroker_plus_sdk._cli._orders_modification_cmd as mod

        modify_file = tmp_path / "modify.json"
        modify_file.write_text(json.dumps(_modify_request_json()))

        fake_resource = _FakeOrderModificationsModify(_make_modified_order())
        fake_client = _FakeClient(fake_resource)

        when(mod).resolve_two_factor_source(...).thenReturn(lambda _: "tok-cached")
        when(mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "modification",
                "modify",
                "1234567",
                "--portfolio",
                "P-FLAG",
                "--order-data-file",
                str(modify_file),
            ],
        )

        assert result.exit_code == 0, result.output + result.stderr
        assert "Portfolio: P-FLAG" in result.output
        assert "[env: SMARTBROKER_PORTFOLIO]" not in result.output

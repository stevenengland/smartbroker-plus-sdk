"""Version-agnostic ParameterSource detection via ``.name`` (PRD #573).

These tests stub ``ctx.get_parameter_source`` to return an object that is *not*
identical to the real ``click.core.ParameterSource`` member but exposes a
matching ``.name``. This mirrors Typer >= 0.26, where the vendored Click enum is
a different class. An enum-identity (``==``) check fails against such an object;
the ``.name`` comparison succeeds.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
import typer
from mockito import mock, verify, when

import smartbroker_plus_sdk._cli._app as app_mod
import smartbroker_plus_sdk._cli._error_handler as error_handler_mod
import smartbroker_plus_sdk._cli._orders_cmd as orders_cmd_mod
from smartbroker_plus_sdk._cli._output_format import OutputFormat
from tests.cli._two_factor_stubs import (  # private-import-allow: test-suite-internal helper
    stub_order_authorisation,
)

_MAIN_DEFAULTS: dict[str, Any] = dict(
    cache_dir=None,
    verbose=0,
    base_url="",
    environment="",
    auth_base_override="",
    api_key="",
    client_id="",
    client_secret="",
    redirect_uri="http://127.0.0.1:8765/callback",
    timeout=30.0,
    non_interactive=False,
)


class TestOutputDefaultSourceByName:
    def test_default_output_source_resolves_to_json_when_not_tty(self) -> None:
        ctx: Any = mock()
        when(ctx).get_parameter_source("output").thenReturn(
            SimpleNamespace(name="DEFAULT")
        )
        when(app_mod)._is_tty().thenReturn(False)
        when(app_mod).configure_cli_logging(0).thenReturn(None)

        app_mod.main(ctx, output=OutputFormat.TABLE, **_MAIN_DEFAULTS)

        assert ctx.obj.output_format == OutputFormat.JSON

    def test_default_output_source_keeps_table_when_tty(self) -> None:
        ctx: Any = mock()
        when(ctx).get_parameter_source("output").thenReturn(
            SimpleNamespace(name="DEFAULT")
        )
        when(app_mod)._is_tty().thenReturn(True)
        when(app_mod).configure_cli_logging(0).thenReturn(None)

        app_mod.main(ctx, output=OutputFormat.TABLE, **_MAIN_DEFAULTS)

        assert ctx.obj.output_format == OutputFormat.TABLE


class TestPortfolioEnvironmentSourceByName:
    def test_environment_source_marks_portfolio_from_env(self) -> None:
        ctx: Any = mock()
        when(ctx).get_parameter_source("portfolio").thenReturn(
            SimpleNamespace(name="ENVIRONMENT")
        )
        stub_order_authorisation(orders_cmd_mod)
        when(orders_cmd_mod).load_payload("x.json").thenReturn({})
        order_data = object()
        when(orders_cmd_mod).extract_order_data(...).thenReturn(order_data)
        when(orders_cmd_mod).confirm_place(...).thenReturn(False)
        when(error_handler_mod)._persist_session_if_active().thenReturn(None)

        with pytest.raises(typer.Exit):
            orders_cmd_mod.place_order(
                ctx=ctx,
                portfolio="P1",
                order_data_file="x.json",
                yes=False,
                two_fa_token=None,
            )

        verify(orders_cmd_mod).confirm_place(
            order_data,
            auto_yes=False,
            portfolio="P1",
            portfolio_from_env=True,
        )

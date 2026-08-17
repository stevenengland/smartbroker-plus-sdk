"""Tests for the positions CLI command."""

from collections.abc import Iterator
from typing import Any

import smartbroker_plus_sdk._cli._positions_cmd as pos_cmd_mod
from mockito import when
from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._output import render_list
from smartbroker_plus_sdk._cli._output_format import OutputFormat
from smartbroker_plus_sdk._cli._positions_cmd import POSITION_VIEW
from smartbroker_plus_sdk import ServerError
from smartbroker_plus_sdk.trading import Position, Positions

_PORTFOLIO_ID = "8904485001"
_ACCOUNT_NUMBER = "DE0099999999"
_POSITION_ISIN = "US67066G1040"


def _make_positions(isin: str = _POSITION_ISIN) -> Positions:
    return Positions.model_validate(
        {
            "items": [
                {
                    "isin": isin,
                    "assetName": "NVIDIA Corp.",
                    "assetQuotation": "UNIT",
                    "instrumentType": "SHARE",
                    "custodyCountry": "DE",
                    "currency": "USD",
                    "units": 10.0,
                }
            ],
            "size": 1,
            "total": 1,
        }
    )


class _FakePositionsResource:
    def __init__(self, positions: Positions) -> None:
        self._data = positions

    def get_positions_for_account(
        self, _portfolio_id: str, _account_id: str, **_kwargs: Any
    ) -> Positions:
        return self._data

    def get_positions(self, _portfolio_id: str, **_kwargs: Any) -> Positions:
        return self._data

    def iter_all(self, _portfolio_id: str, **_kwargs: Any) -> Iterator[Position]:
        yield from self._data.items


class _FakeClient:
    def __init__(self, positions: Positions) -> None:
        self.positions = _FakePositionsResource(positions)


class _ErrorPositionsResource:
    def get_positions_for_account(
        self, _portfolio_id: str, _account_id: str, **_kwargs: Any
    ) -> Positions:
        raise ServerError("server error")


class _ErrorClient:
    def __init__(self) -> None:
        self.positions = _ErrorPositionsResource()


def test_positions_help(runner: Any) -> None:
    result = runner.invoke(app, ["positions", "--help"])
    assert result.exit_code == 0
    assert "list" in result.output
    assert "get" in result.output


def test_positions_list_subcommand_exists(runner: Any) -> None:
    result = runner.invoke(app, ["positions", "list", "--help"])
    assert result.exit_code == 0
    assert "--portfolio" in result.output
    assert "--account" in result.output


def test_positions_list_help_advertises_env_vars(runner: Any) -> None:
    result = runner.invoke(app, ["positions", "list", "--help"])
    assert result.exit_code == 0
    assert "SMARTBROKER_ACCOUNT" in result.output
    assert "SMARTBROKER_PAGE_SIZE" in result.output


def test_positions_list_account_option_cites_model_fields() -> None:
    from typing import cast
    import click
    import typer

    click_app = cast(click.Group, typer.main.get_command(app))
    positions_group = cast(click.Group, click_app.commands["positions"])
    list_cmd = positions_group.commands["list"]
    account_opt = cast(
        click.Option, next(p for p in list_cmd.params if p.name == "account_number")
    )
    assert "Portfolio.security_accounts[].accountNumber" in (account_opt.help or "")
    assert "Portfolio.crypto_accounts[].accountNumber" in (account_opt.help or "")


def test_positions_get_subcommand_exists(runner: Any) -> None:
    result = runner.invoke(app, ["positions", "get", "--help"])
    assert result.exit_code == 0
    assert "ISIN" in result.output
    assert "--portfolio" in result.output


def test_positions_for_account_subcommand_exists(runner: Any) -> None:
    result = runner.invoke(app, ["positions", "for-account", "--help"])
    assert result.exit_code == 0
    assert "--portfolio" in result.output


def test_positions_for_account_help_advertises_portfolio_env_var(runner: Any) -> None:
    result = runner.invoke(app, ["positions", "for-account", "--help"])
    assert result.exit_code == 0
    assert "SMARTBROKER_PORTFOLIO" in result.output


def test_positions_for_account_rejects_legacy_portfolio_id_flag(runner: Any) -> None:
    positions = _make_positions()
    when(pos_cmd_mod).make_client(...).thenReturn(_FakeClient(positions))

    result = runner.invoke(
        app,
        ["positions", "for-account", _ACCOUNT_NUMBER, "--portfolio-id", _PORTFOLIO_ID],
    )

    assert result.exit_code != 0


class TestPositionsForAccountPortfolioEnvSupport:
    def test_env_supplies_portfolio_when_flag_absent(
        self, runner: Any, monkeypatch: Any
    ) -> None:
        monkeypatch.setenv("SMARTBROKER_PORTFOLIO", _PORTFOLIO_ID)
        client = _PortfolioCapturingClient(_make_positions())
        when(pos_cmd_mod).make_client(...).thenReturn(client)

        result = runner.invoke(app, ["positions", "for-account", _ACCOUNT_NUMBER])

        assert result.exit_code == 0, result.output + result.stderr
        assert client.positions.portfolio_id == _PORTFOLIO_ID

    def test_explicit_flag_overrides_env(self, runner: Any, monkeypatch: Any) -> None:
        monkeypatch.setenv("SMARTBROKER_PORTFOLIO", "P-ENV")
        client = _PortfolioCapturingClient(_make_positions())
        when(pos_cmd_mod).make_client(...).thenReturn(client)

        result = runner.invoke(
            app,
            [
                "positions",
                "for-account",
                _ACCOUNT_NUMBER,
                "--portfolio",
                _PORTFOLIO_ID,
            ],
        )

        assert result.exit_code == 0, result.output + result.stderr
        assert client.positions.portfolio_id == _PORTFOLIO_ID


def test_positions_for_account_help_cites_model_fields(runner: Any) -> None:
    result = runner.invoke(app, ["positions", "for-account", "--help"])
    assert result.exit_code == 0
    assert "Portfolio.security_accounts[].accountNumber" in result.output
    assert "Portfolio.crypto_accounts[].accountNumber" in result.output


def test_positions_for_account_renders_isin(runner: Any) -> None:
    positions = _make_positions(isin="DE0007100000")
    when(pos_cmd_mod).make_client(...).thenReturn(_FakeClient(positions))

    result = runner.invoke(
        app,
        ["positions", "for-account", _ACCOUNT_NUMBER, "--portfolio", _PORTFOLIO_ID],
    )

    assert result.exit_code == 0
    assert "DE0007100000" in result.output


def test_positions_for_account_missing_portfolio_id_non_tty_exits_nonzero(
    runner: Any,
) -> None:
    positions = _make_positions()
    when(pos_cmd_mod).make_client(...).thenReturn(_FakeClient(positions))

    result = runner.invoke(app, ["positions", "for-account", _ACCOUNT_NUMBER])

    assert result.exit_code != 0


def test_positions_for_account_sdk_error_propagates_via_error_handler(
    runner: Any,
) -> None:
    when(pos_cmd_mod).make_client(...).thenReturn(_ErrorClient())

    result = runner.invoke(
        app,
        ["positions", "for-account", _ACCOUNT_NUMBER, "--portfolio", _PORTFOLIO_ID],
    )

    assert result.exit_code != 0


def test_positions_get_renders_matching_isin(runner: Any) -> None:
    positions = _make_positions(isin=_POSITION_ISIN)
    when(pos_cmd_mod).make_client(...).thenReturn(_FakeClient(positions))

    result = runner.invoke(
        app,
        ["positions", "get", _POSITION_ISIN, "--portfolio", _PORTFOLIO_ID],
    )

    assert result.exit_code == 0
    assert _POSITION_ISIN in result.output


def test_positions_get_missing_isin_reports_identifier(runner: Any) -> None:
    positions = _make_positions(isin="DE0007100000")
    when(pos_cmd_mod).make_client(...).thenReturn(_FakeClient(positions))

    result = runner.invoke(
        app,
        ["positions", "get", "US67066G1040", "--portfolio", _PORTFOLIO_ID],
    )

    assert result.exit_code != 0
    assert "No position with ISIN US67066G1040 found." in result.output


def _make_position_wide() -> Position:
    return Position.model_validate(
        {
            "isin": "US0231351067",
            "assetName": "Amazon.com Inc.",
            "assetShortCode": "AMZN",
            "assetQuotation": "UNIT",
            "instrumentType": "SHARE",
            "custodyCountry": "DE",
            "currency": "USD",
            "units": 3.0,
            "marketValue": 550.25,
            "profitLossAbs": 45.1,
            "profitLossRel": 0.089,
        }
    )


def _wide_positions_output() -> str:
    import smartbroker_plus_sdk._cli._output as _output_mod
    from io import StringIO

    from rich.console import Console

    buf = StringIO()
    orig = _output_mod._console
    _output_mod._console = Console(
        file=buf, width=300, no_color=True, force_terminal=False, legacy_windows=False
    )
    try:
        cli_ctx = CliContext(output_format=OutputFormat.WIDE)
        render_list(cli_ctx, [_make_position_wide()], total=1, view=POSITION_VIEW)
        return buf.getvalue()
    finally:
        _output_mod._console = orig


def test_positions_list_wide_columns() -> None:
    output = _wide_positions_output()
    for header in (
        "Asset Short Code",
        "Market Value",
        "Profit/Loss Abs",
        "Profit/Loss Rel",
    ):
        assert header in output, f"Missing wide column header: {header!r}"


def test_positions_renamed_standard_headers() -> None:
    output = _wide_positions_output()
    for header in ("Purchase Price", "Current Price", "Purchase Value"):
        assert header in output, f"Missing renamed header: {header!r}"
    for old_header in ("PurchasePrice", "CurrentPrice", "PurchaseValue"):
        assert old_header not in output, f"Old header still present: {old_header!r}"


class _CapturingPositionsResource:
    def __init__(self, positions: Positions) -> None:
        self._data = positions
        self.account_id: str | None = None
        self.page_size: int | None = None

    def get_positions_for_account(
        self, _portfolio_id: str, account_id: str, *, filters: Any
    ) -> Positions:
        self.account_id = account_id
        self.page_size = filters.paging.page_size
        return self._data

    def get_positions(self, _portfolio_id: str, *, filters: Any) -> Positions:
        self.page_size = filters.paging.page_size
        return self._data


class _CapturingClient:
    def __init__(self, positions: Positions) -> None:
        self.positions = _CapturingPositionsResource(positions)


class TestPositionsListAccountEnvSupport:

    def test_env_supplies_account_when_flag_absent(
        self, runner: Any, monkeypatch: Any
    ) -> None:
        monkeypatch.setenv("SMARTBROKER_ACCOUNT", _ACCOUNT_NUMBER)
        client = _CapturingClient(_make_positions())
        when(pos_cmd_mod).make_client(...).thenReturn(client)

        result = runner.invoke(app, ["positions", "list", "--portfolio", _PORTFOLIO_ID])

        assert result.exit_code == 0, result.output + result.stderr
        assert client.positions.account_id == _ACCOUNT_NUMBER

    def test_explicit_flag_overrides_env(self, runner: Any, monkeypatch: Any) -> None:
        monkeypatch.setenv("SMARTBROKER_ACCOUNT", "DE0000000000")
        client = _CapturingClient(_make_positions())
        when(pos_cmd_mod).make_client(...).thenReturn(client)

        result = runner.invoke(
            app,
            [
                "positions",
                "list",
                "--portfolio",
                _PORTFOLIO_ID,
                "--account",
                _ACCOUNT_NUMBER,
            ],
        )

        assert result.exit_code == 0, result.output + result.stderr
        assert client.positions.account_id == _ACCOUNT_NUMBER


class _PortfolioCapturingPositionsResource:
    def __init__(self, positions: Positions) -> None:
        self._data = positions
        self.portfolio_id: str | None = None

    def get_positions(self, portfolio_id: str, *, filters: Any) -> Positions:
        self.portfolio_id = portfolio_id
        return self._data

    def get_positions_for_account(
        self, portfolio_id: str, _account_id: str, *, filters: Any
    ) -> Positions:
        self.portfolio_id = portfolio_id
        return self._data

    def iter_all(self, portfolio_id: str, **_kwargs: Any) -> Iterator[Position]:
        self.portfolio_id = portfolio_id
        yield from self._data.items


class _PortfolioCapturingClient:
    def __init__(self, positions: Positions) -> None:
        self.positions = _PortfolioCapturingPositionsResource(positions)


class TestPositionsListPortfolioEnvSupport:
    def test_env_supplies_portfolio_when_flag_absent(
        self, runner: Any, monkeypatch: Any
    ) -> None:
        monkeypatch.setenv("SMARTBROKER_PORTFOLIO", _PORTFOLIO_ID)
        client = _PortfolioCapturingClient(_make_positions())
        when(pos_cmd_mod).make_client(...).thenReturn(client)

        result = runner.invoke(app, ["positions", "list"])

        assert result.exit_code == 0, result.output + result.stderr
        assert client.positions.portfolio_id == _PORTFOLIO_ID

    def test_explicit_flag_overrides_env(self, runner: Any, monkeypatch: Any) -> None:
        monkeypatch.setenv("SMARTBROKER_PORTFOLIO", "P-ENV")
        client = _PortfolioCapturingClient(_make_positions())
        when(pos_cmd_mod).make_client(...).thenReturn(client)

        result = runner.invoke(app, ["positions", "list", "--portfolio", _PORTFOLIO_ID])

        assert result.exit_code == 0, result.output + result.stderr
        assert client.positions.portfolio_id == _PORTFOLIO_ID

    def test_help_advertises_portfolio_env_var(self, runner: Any) -> None:
        result = runner.invoke(app, ["positions", "list", "--help"])

        assert result.exit_code == 0
        assert "SMARTBROKER_PORTFOLIO" in result.output


class TestPositionsListPageSizeEnvSupport:

    def test_env_supplies_page_size_when_flag_absent(
        self, runner: Any, monkeypatch: Any
    ) -> None:
        monkeypatch.setenv("SMARTBROKER_PAGE_SIZE", "6")
        client = _CapturingClient(_make_positions())
        when(pos_cmd_mod).make_client(...).thenReturn(client)

        result = runner.invoke(app, ["positions", "list", "--portfolio", _PORTFOLIO_ID])

        assert result.exit_code == 0, result.output + result.stderr
        assert client.positions.page_size == 6

    def test_explicit_flag_overrides_env(self, runner: Any, monkeypatch: Any) -> None:
        monkeypatch.setenv("SMARTBROKER_PAGE_SIZE", "6")
        client = _CapturingClient(_make_positions())
        when(pos_cmd_mod).make_client(...).thenReturn(client)

        result = runner.invoke(
            app,
            [
                "positions",
                "list",
                "--portfolio",
                _PORTFOLIO_ID,
                "--page-size",
                "15",
            ],
        )

        assert result.exit_code == 0, result.output + result.stderr
        assert client.positions.page_size == 15

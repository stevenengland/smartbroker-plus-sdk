"""Tests for the profile CLI command."""

from io import StringIO
from typing import Any

import smartbroker_plus_sdk._cli._profile_cmd as profile_cmd_mod
from mockito import when
from rich.console import Console
from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._output import render_list
from smartbroker_plus_sdk._cli._output_format import OutputFormat
from smartbroker_plus_sdk._cli._profile_cmd import _PROFILE_VIEW
from smartbroker_plus_sdk import CustomerProfileAccountNumbers


def _make_account_numbers(
    account: str = "8904485001",
    custody: str = "8904485002",
    customer: str = "1122334455",
) -> CustomerProfileAccountNumbers:
    return CustomerProfileAccountNumbers.model_validate(
        {
            "accountNumber": account,
            "custodyAccountNumber": custody,
            "customerNumber": customer,
        }
    )


class _FakeProfileResource:
    def __init__(self, record: CustomerProfileAccountNumbers) -> None:
        self._record = record

    def get_account_numbers(self) -> CustomerProfileAccountNumbers:
        return self._record


class _FakeClient:
    def __init__(self, record: CustomerProfileAccountNumbers) -> None:
        self.profile = _FakeProfileResource(record)


def test_profile_help(runner: Any) -> None:
    result = runner.invoke(app, ["profile", "--help"])
    assert result.exit_code == 0
    assert "account-numbers" in result.output


def test_profile_account_numbers_renders_account(runner: Any) -> None:
    record = _make_account_numbers(account="9999999999")
    when(profile_cmd_mod).make_client(...).thenReturn(_FakeClient(record))

    result = runner.invoke(app, ["profile", "account-numbers"])

    assert result.exit_code == 0
    assert "9999999999" in result.output


def test_profile_account_numbers_detail_output(runner: Any) -> None:
    record = _make_account_numbers(account="8800000001")
    when(profile_cmd_mod).make_client(...).thenReturn(_FakeClient(record))

    result = runner.invoke(app, ["--output", "detail", "profile", "account-numbers"])

    assert result.exit_code == 0
    assert "8800000001" in result.output


def _wide_profile_output() -> str:
    import smartbroker_plus_sdk._cli._output as _output_mod

    buf = StringIO()
    orig = _output_mod._console
    _output_mod._console = Console(
        file=buf, width=300, no_color=True, force_terminal=False, legacy_windows=False
    )
    try:
        cli_ctx = CliContext(output_format=OutputFormat.WIDE)
        render_list(
            cli_ctx,
            [_make_account_numbers()],
            total=1,
            view=_PROFILE_VIEW,
        )
        return buf.getvalue()
    finally:
        _output_mod._console = orig


def test_profile_renamed_standard_headers() -> None:
    output = _wide_profile_output()
    for header in ("Account Number", "Custody Account Number", "Customer Number"):
        assert header in output, f"Missing renamed header: {header!r}"
    for old_header in ("AccountNumber", "CustodyAccountNumber", "CustomerNumber"):
        assert old_header not in output, f"Old header still present: {old_header!r}"

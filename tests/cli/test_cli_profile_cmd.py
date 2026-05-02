"""Tests for the profile CLI command."""

from typing import Any

import smartbroker_plus_sdk._cli._profile_cmd as profile_cmd_mod
from mockito import when
from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk._models._profile import CustomerProfileAccountNumbers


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

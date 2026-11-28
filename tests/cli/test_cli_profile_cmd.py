"""Tests for the profile CLI command."""

from tests._fake_broker import (
    B2B,
    FakeBroker,
)
from tests.cli._harness import (
    Sbplus,
)

_ACCOUNT_NUMBERS = f"{B2B}/profiles/me/account-numbers"


def _account_numbers_json(
    account: str = "8904485001",
    custody: str = "8904485002",
    customer: str = "1122334455",
) -> dict[str, str]:
    return {
        "accountNumber": account,
        "custodyAccountNumber": custody,
        "customerNumber": customer,
    }


def test_profile_help(sbplus: Sbplus) -> None:
    result = sbplus("profile", "--help")
    assert result.exit_code == 0
    assert "account-numbers" in result.output


def test_profile_account_numbers_renders_account(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    route = serve.on(
        "GET", _ACCOUNT_NUMBERS, json=_account_numbers_json(account="9999999999")
    )

    result = sbplus("-o", "table", "profile", "account-numbers")

    assert result.exit_code == 0, result.output
    assert route.hits == 1
    assert "9999999999" in result.stdout


def test_profile_account_numbers_detail_output(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    serve.on("GET", _ACCOUNT_NUMBERS, json=_account_numbers_json(account="8800000001"))

    result = sbplus("--output", "detail", "profile", "account-numbers")

    assert result.exit_code == 0, result.output
    assert "8800000001" in result.stdout


def test_profile_renamed_standard_headers(sbplus: Sbplus, serve: FakeBroker) -> None:
    serve.on("GET", _ACCOUNT_NUMBERS, json=_account_numbers_json())

    result = sbplus("-o", "wide", "profile", "account-numbers")

    assert result.exit_code == 0, result.output
    for header in ("Account Number", "Custody Account Number", "Customer Number"):
        assert header in result.stdout, f"Missing renamed header: {header!r}"
    for old_header in ("AccountNumber", "CustodyAccountNumber", "CustomerNumber"):
        assert (
            old_header not in result.stdout
        ), f"Old header still present: {old_header!r}"

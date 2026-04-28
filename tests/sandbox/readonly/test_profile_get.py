"""Readonly sandbox: profile account numbers."""

from __future__ import annotations

from smartbroker_plus_sdk import CustomerProfileAccountNumbers, SmartbrokerClient


def test_profile_get_account_numbers(sandbox_client: SmartbrokerClient) -> None:
    result = sandbox_client.profile.get_account_numbers()

    assert isinstance(result, CustomerProfileAccountNumbers)
    assert result.account_number

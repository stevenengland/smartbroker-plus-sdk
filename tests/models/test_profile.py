"""Tests for profile models deserialization."""

import pytest
from pydantic import ValidationError

from smartbroker_plus_api._models._profile import CustomerProfileAccountNumbers


def _profile_json() -> dict[str, object]:
    return {
        "accountNumber": "8904485001",
        "custodyAccountNumber": "123456789",
        "customerNumber": "CU-999",
    }


class TestCustomerProfileAccountNumbers:
    """CustomerProfileAccountNumbers deserializes vendor JSON with camelCase aliases."""

    def test_deserializes_from_camel_case(self) -> None:
        profile = CustomerProfileAccountNumbers.model_validate(_profile_json())
        assert profile.account_number == "8904485001"
        assert profile.custody_account_number == "123456789"
        assert profile.customer_number == "CU-999"

    def test_populate_by_name_allows_snake_case_construction(self) -> None:
        profile = CustomerProfileAccountNumbers.model_validate(
            {
                "account_number": "8904485001",
                "custody_account_number": "123456789",
                "customer_number": "CU-999",
            }
        )
        assert profile.account_number == "8904485001"

    def test_missing_required_field_raises(self) -> None:
        with pytest.raises(ValidationError):
            CustomerProfileAccountNumbers.model_validate(
                {"accountNumber": "8904485001", "custodyAccountNumber": "123456789"}
            )

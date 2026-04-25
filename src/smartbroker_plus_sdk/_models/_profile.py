"""Pydantic models for the Profile API endpoint."""

from pydantic import BaseModel, ConfigDict, Field


class CustomerProfileAccountNumbers(BaseModel):
    """Account number identifiers for the authenticated customer profile."""

    account_number: str = Field(alias="accountNumber")  # noqa: WPS110
    custody_account_number: str = Field(alias="custodyAccountNumber")
    customer_number: str = Field(alias="customerNumber")

    model_config = ConfigDict(populate_by_name=True)

"""Pydantic models for the Account Transactions API endpoints."""

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from smartbroker_plus_api._models._common import TransactionType

_POPULATE_BY_NAME = ConfigDict(populate_by_name=True)


class RestAccountTransaction(BaseModel):
    """A single account transaction entry."""

    transaction_id: Optional[str] = Field(None, alias="transactionId")
    account_number: Optional[str] = Field(None, alias="accountNumber")
    value_date: Optional[str] = Field(None, alias="valueDate")
    booking_date: Optional[str] = Field(None, alias="bookingDate")
    transaction_type: Optional[TransactionType] = Field(None, alias="transactionType")
    currency_short_code: Optional[str] = Field(None, alias="currencyShortCode")
    amount: Optional[str] = None
    comment1: Optional[str] = None
    comment2: Optional[str] = None
    booking_text: Optional[str] = Field(None, alias="bookingText")
    counter_party_account_number: Optional[str] = Field(
        None, alias="counterPartyAccountNumber"
    )
    counter_party_name: Optional[str] = Field(None, alias="counterPartyName")
    reference_id: Optional[int] = Field(None, alias="referenceId")

    model_config = _POPULATE_BY_NAME


class AccountTransactions(BaseModel):
    """Response wrapper for account transaction list endpoints."""

    account_transaction_list: list[RestAccountTransaction] = Field(
        alias="accountTransactionList"
    )
    total_rows: Optional[int] = Field(None, alias="totalRows")

    model_config = _POPULATE_BY_NAME

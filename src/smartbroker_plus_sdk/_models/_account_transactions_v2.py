"""Pydantic models for the V2 Account Transactions endpoint.

The V2 record replaces V1's flat row with nested blocks: the booking's own
account, its counterparty, the security it settles, the FX rate behind a
cross-currency booking, and free-text comments. Every field is optional
because the captured corpus omits most of them on most rows — a payment
carries no ``securityDetails``, a same-currency booking no ``deviseDetails``.

See docs/api_official/captured_responses/account_transactions_v2/ for the
observed shape and that directory's README for what the corpus never
witnessed.
"""

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from smartbroker_plus_sdk._models._common import (
    CancellationType,
    InstrumentType,
    TransactionState,
    TransactionType,
)

_POPULATE_BY_NAME = ConfigDict(populate_by_name=True)


class AccountDetailsV2(BaseModel):
    """Cash account behind one side of a transaction.

    Bound to both the booking account and its counterparty; the counterparty
    side is the one that carries ``customer_name``.
    """

    account_number: Optional[str] = Field(None, alias="accountNumber")
    iban: Optional[str] = None
    account_currency: Optional[str] = Field(None, alias="accountCurrency")
    account_product: Optional[str] = Field(None, alias="accountProduct")
    customer_name: Optional[str] = Field(None, alias="customerName")

    model_config = _POPULATE_BY_NAME


class SecurityDetailsV2(BaseModel):
    """Instrument a transaction settles, absent on pure cash bookings."""

    isin: Optional[str] = None
    display_name: Optional[str] = Field(None, alias="displayName")
    instrument_type: Optional[InstrumentType] = Field(None, alias="instrumentType")
    unit_info: Optional[str] = Field(None, alias="unitInfo")

    model_config = _POPULATE_BY_NAME


class DeviseDetailsV2(BaseModel):
    """Exchange rate applied to a cross-currency booking.

    Never observed: every transaction in the corpus settles in the account's
    own currency. Modelled from swagger — see the Known Absences section of
    docs/api_official/captured_responses/README.md.
    """

    exchange_rate: Optional[float] = Field(None, alias="exchangeRate")
    exchange_rate_counter: Optional[float] = Field(None, alias="exchangeRateCounter")
    sender_currency: Optional[str] = Field(None, alias="senderCurrency")
    receiver_currency: Optional[str] = Field(None, alias="receiverCurrency")

    model_config = _POPULATE_BY_NAME


class AdditionalInformationV2(BaseModel):
    """Free-text comment lines the vendor attaches to a transaction."""

    comment1: Optional[str] = None
    comment2: Optional[str] = None
    comment3: Optional[str] = None
    comment4: Optional[str] = None

    model_config = _POPULATE_BY_NAME


class AccountTransactionV2(BaseModel):
    """A single V2 account transaction entry."""

    internal_transaction_id: Optional[str] = Field(None, alias="internalTransactionId")
    reference_id: Optional[int] = Field(None, alias="referenceId")
    value_date: Optional[str] = Field(None, alias="valueDate")
    booking_date: Optional[str] = Field(None, alias="bookingDate")
    transaction_type: Optional[TransactionType] = Field(None, alias="transactionType")
    transaction_state: Optional[TransactionState] = Field(
        None, alias="transactionState"
    )
    amount: Optional[float] = None
    booking_text: Optional[str] = Field(None, alias="bookingText")
    cancellable: Optional[bool] = None
    cancellation_type: Optional[CancellationType] = Field(
        None, alias="cancellationType"
    )
    account_details: Optional[AccountDetailsV2] = Field(None, alias="accountDetails")
    account_details_counter_party: Optional[AccountDetailsV2] = Field(
        None, alias="accountDetailsCounterParty"
    )
    security_details: Optional[SecurityDetailsV2] = Field(None, alias="securityDetails")
    devise_details: Optional[DeviseDetailsV2] = Field(None, alias="deviseDetails")
    additional_information: Optional[AdditionalInformationV2] = Field(
        None, alias="additionalInformation"
    )

    model_config = _POPULATE_BY_NAME


class AccountTransactionsV2(BaseModel):
    """Response wrapper for the V2 account transaction list endpoint.

    ``total_rows`` carries the count the server reported, unchanged and
    advisory. What it counts is the server's business: this endpoint reports
    the whole result set today, while the orders listing reports the length of
    the page it just returned. Page walks therefore terminate on page shape
    rather than on this number, and no caller should read it as a guarantee.
    """

    account_transaction_list: list[AccountTransactionV2] = Field(
        default_factory=list, alias="accountTransactionList"
    )
    total_rows: Optional[int] = Field(None, alias="totalRows")

    model_config = _POPULATE_BY_NAME

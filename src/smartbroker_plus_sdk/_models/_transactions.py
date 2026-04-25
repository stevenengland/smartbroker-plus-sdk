"""Models for the Smartbroker+ transaction-service API."""

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class TransactionStatusValue(str, Enum):
    """Possible status values for a TAN transaction."""

    PENDING = "PENDING"
    APPROVED = "APPROVED"
    DENIED = "DENIED"
    TIMED_OUT = "TIMED_OUT"


class TransactionMode(str, Enum):
    """Mode of a TAN transaction."""

    SIGNATURE = "SIGNATURE"
    VERIFICATION_CODE = "VERIFICATION_CODE"
    ALL = "ALL"


class TransactionDetailType(str, Enum):
    """Display type of a transaction detail entry."""

    DATE_TIME = "DATE_TIME"
    TEXT = "TEXT"
    CURRENCY = "CURRENCY"
    TITLE = "TITLE"


class TransactionDetail(BaseModel):
    """A single detail entry within a transaction."""

    key: Optional[str] = None
    value: Optional[str] = None  # noqa: WPS110
    type: Optional[TransactionDetailType] = None


class Transaction(BaseModel):
    """A pending TAN transaction."""

    id: str  # noqa: WPS125
    profile_id: str = Field(alias="profileId")
    correlation_id: Optional[str] = Field(default=None, alias="correlationId")
    title: str
    calculated_tan: str = Field(alias="calculatedTan")
    details: list[TransactionDetail]
    status: TransactionStatusValue
    mode: TransactionMode
    created_at: datetime = Field(alias="createdAt")

    model_config = {"populate_by_name": True}


class TransactionStatus(BaseModel):
    """Wrapper returned by the transaction status endpoint."""

    status: TransactionStatusValue

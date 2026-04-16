"""Pydantic models for the Marketstate API endpoints."""

from datetime import datetime as _datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

_POPULATE_BY_NAME = ConfigDict(populate_by_name=True)


class CloseData(BaseModel):
    """Closing price data for a market instrument."""

    value: Optional[float] = None  # noqa: WPS110
    datetime: Optional[_datetime] = None
    is_indicative: Optional[bool] = Field(None, alias="isIndicative")

    model_config = _POPULATE_BY_NAME


class QuoteData(BaseModel):
    """Live quote data (bid or ask) for a market instrument."""

    value: Optional[float] = None  # noqa: WPS110
    quantity: Optional[float] = None
    datetime: Optional[_datetime] = None

    model_config = _POPULATE_BY_NAME


class Marketstate(BaseModel):
    """Market state and pricing data for an instrument."""

    isin: Optional[str] = None
    source_id: Optional[str] = Field(None, alias="sourceId")
    currency: Optional[str] = None
    quotation_type: Optional[str] = Field(None, alias="quotationType")
    quality: Optional[str] = None
    bid: Optional[QuoteData] = None
    ask: Optional[QuoteData] = None
    bid_close: Optional[CloseData] = Field(None, alias="bidClose")
    bid_previous_close: Optional[CloseData] = Field(None, alias="bidPreviousClose")
    ask_close: Optional[CloseData] = Field(None, alias="askClose")
    ask_previous_close: Optional[CloseData] = Field(None, alias="askPreviousClose")

    model_config = _POPULATE_BY_NAME

"""Pydantic models for the Tradeability API endpoints."""

from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from smartbroker_plus_sdk._models._common import (
    AssetQuotation,
    InstrumentType,
    OrderModel,
    ValidityType,
)

TURBOCERTIFICATE_NOT_ALLOWED = "TURBOCERTIFICATE_NOT_ALLOWED"
"""Authorized-reason code marking turbo-certificate trading as blocked."""

_POPULATE_BY_NAME = ConfigDict(populate_by_name=True)


class RiskHint(str, Enum):
    """Risk classification hint for a tradeable instrument."""

    NO_EXPERIENCE = "NO_EXPERIENCE"
    GREY_TARGET_MARKET = "GREY_TARGET_MARKET"
    NEGATIVE_TARGET_MARKET = "NEGATIVE_TARGET_MARKET"


class AssetDetails(BaseModel):
    """Static metadata about the financial instrument being checked."""

    name: str
    isin: str
    quotation: AssetQuotation
    instrument_type: InstrumentType = Field(alias="instrumentType")
    is_priip_necessary: bool = Field(alias="isPriipNecessary")
    is_kid_available: bool = Field(alias="isKidAvailable")
    is_turbo_certificate: Optional[bool] = Field(None, alias="isTurboCertificate")

    model_config = _POPULATE_BY_NAME


class Exchange(BaseModel):
    """A single tradeable exchange with its supported order models and validity types."""

    short_code: Optional[str] = Field(None, alias="shortCode")
    display_name: Optional[str] = Field(None, alias="displayName")
    currency_short_code: Optional[str] = Field(None, alias="currencyShortCode")
    models: list[OrderModel] = Field(default_factory=list)
    validity_types: list[ValidityType] = Field(
        default_factory=list,
        alias="validityTypes",
    )

    model_config = _POPULATE_BY_NAME


class TradeableExchanges(BaseModel):
    """Buy or sell side tradeability data including exchanges and authorization status."""

    authorized: Optional[bool] = None
    tradeable: Optional[bool] = None
    asset_details: Optional[AssetDetails] = Field(None, alias="assetDetails")
    risk_hints: list[RiskHint] = Field(default_factory=list, alias="riskHints")
    exchanges: list[Exchange] = Field(default_factory=list)
    authorized_reasons: list[str] = Field(
        default_factory=list,
        alias="authorizedReasons",
    )
    tradeable_reasons: list[str] = Field(
        default_factory=list,
        alias="tradeableReasons",
    )

    model_config = _POPULATE_BY_NAME

    @property
    def is_turbo_certificate_blocked(self) -> bool:
        """True only when this side is blocked by the turbo-certificate restriction."""
        return (
            self.authorized is False
            and TURBOCERTIFICATE_NOT_ALLOWED in self.authorized_reasons
        )


class Tradeability(BaseModel):
    """Tradeability result for an instrument within a portfolio."""

    tradeable: Optional[bool] = None
    buy: Optional[TradeableExchanges] = None
    sell: Optional[TradeableExchanges] = None

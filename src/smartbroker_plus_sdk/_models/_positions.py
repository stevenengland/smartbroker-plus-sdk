"""Pydantic models for the Positions API endpoints."""

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from smartbroker_plus_sdk._models._common import AssetQuotation, InstrumentType

_POPULATE_BY_NAME = ConfigDict(populate_by_name=True)


class Position(BaseModel):
    """A single securities holding within a portfolio account."""

    isin: str
    asset_name: str = Field(alias="assetName")
    asset_quotation: AssetQuotation = Field(alias="assetQuotation")
    instrument_type: InstrumentType = Field(alias="instrumentType")
    custody_country: str = Field(alias="custodyCountry")
    currency: str
    units: float
    asset_short_code: Optional[str] = Field(None, alias="assetShortCode")
    purchase_price_trade_currency: Optional[float] = Field(
        None, alias="purchasePriceTradeCurrency"
    )
    current_price_trade_currency: Optional[float] = Field(
        None, alias="currentPriceTradeCurrency"
    )
    purchase_value: Optional[float] = Field(None, alias="purchaseValue")
    market_value: Optional[float] = Field(None, alias="marketValue")
    market_value_trade_currency: Optional[float] = Field(
        None, alias="marketValueTradeCurrency"
    )
    profit_loss_abs: Optional[float] = Field(None, alias="profitLossAbs")
    profit_loss_abs_trade_currency: Optional[float] = Field(
        None, alias="profitLossAbsTradeCurrency"
    )
    profit_loss_rel: Optional[float] = Field(None, alias="profitLossRel")

    model_config = _POPULATE_BY_NAME


class Positions(BaseModel):
    """Paginated list of positions (V1 response)."""

    items: list[Position]  # noqa: WPS110
    size: int
    total: int

    model_config = _POPULATE_BY_NAME

"""Pydantic models for the Cost Report API endpoints."""

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from smartbroker_plus_api._models._common import CostReportPositionType, InstrumentType

_POPULATE_BY_NAME = ConfigDict(populate_by_name=True)


class CostReportPosition(BaseModel):
    """A single line item in a cost report."""

    position_type: Optional[CostReportPositionType] = Field(None, alias="positionType")
    amount: Optional[str] = None
    percentage: Optional[str] = None

    model_config = _POPULATE_BY_NAME


class CostReportOrderData(BaseModel):
    """Order metadata attached to a cost report."""

    depot_number: Optional[str] = Field(None, alias="depotNumber")
    account_number: Optional[str] = Field(None, alias="accountNumber")
    quotation: Optional[str] = None
    isin: Optional[str] = None
    exchange: Optional[str] = None
    instrument_type: Optional[InstrumentType] = Field(None, alias="instrumentType")
    numbers: Optional[str] = None
    price: Optional[str] = None
    trade_currency: Optional[str] = Field(None, alias="tradeCurrency")

    model_config = _POPULATE_BY_NAME


class CostReport(BaseModel):
    """Cost report for a previous order calculation."""

    order_data: Optional[CostReportOrderData] = Field(None, alias="orderData")
    costs_data: list[CostReportPosition] = Field(
        default_factory=list, alias="costsData"
    )
    costs_on_return_data: list[CostReportPosition] = Field(
        default_factory=list, alias="costsOnReturnData"
    )

    model_config = _POPULATE_BY_NAME

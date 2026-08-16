"""Pydantic models for the Orders API endpoints."""

from __future__ import annotations

from types import MappingProxyType
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from smartbroker_plus_sdk._models._common import (
    AssetQuotation,
    InstrumentType,
    OrderDirection,
    OrderModel,
    OrderState,
    StatusDetail,
    TrailingStopType,
    ValidityType,
)

_POPULATE_BY_NAME = ConfigDict(populate_by_name=True)

_ORDER_TYPE_REQUIRED_FIELDS = MappingProxyType(
    {
        OrderModel.LIMIT: ("limit",),
        OrderModel.STOP_MARKET: ("stop_limit",),
        OrderModel.STOP_LIMIT: ("stop_limit",),
        OrderModel.TRAILING_STOP_LOSS: ("trailing_stop", "trailing_stop_type"),
        OrderModel.ONE_CANCELS_THE_OTHER: ("limit", "stop_limit"),
    }
)


def _check_sell_custody_country(
    direction: OrderDirection,
    custody_country: Optional[str],
) -> None:
    if direction is OrderDirection.SELL and custody_country is None:
        raise ValueError("custody_country is required for SELL orders")


# ---------------------------------------------------------------------------
# Request models (SDK user → API)
# ---------------------------------------------------------------------------


class OrderRequest(BaseModel):
    """Input for basic order calculation.

    Args:
        direction: Buy or sell.
        isin: Instrument ISIN.
        exchange: Exchange short code (e.g. "NAD").
        model: Order type (MARKET, LIMIT, STOP_MARKET, etc.).
        units: Number of units / nominal amount.
        limit: Limit price (required for LIMIT / OCO).
        stop_limit: Stop price (required for STOP_MARKET / STOP_LIMIT / OCO).
        trailing_stop: Trailing distance (required for TRAILING_STOP_LOSS).
        trailing_stop_type: ABSOLUTE or PERCENTAGE (required for TSL).
        validity_type: Order validity period.
        validity_date_time: Expiry timestamp (for GOOD_FOR_DATE).
        custody_country: Required when direction is SELL.
        account_number: Required for crypto orders.
    """

    direction: OrderDirection
    isin: str
    exchange: str
    model: OrderModel
    units: float
    limit: Optional[float] = None
    stop_limit: Optional[float] = Field(default=None, serialization_alias="stopLimit")
    trailing_stop: Optional[float] = Field(
        default=None, serialization_alias="trailingStop"
    )
    trailing_stop_type: Optional[TrailingStopType] = Field(
        default=None, serialization_alias="trailingStopType"
    )
    validity_type: Optional[ValidityType] = Field(
        default=None, serialization_alias="validityType"
    )
    validity_date_time: Optional[str] = Field(
        default=None, serialization_alias="validityDateTime"
    )
    custody_country: Optional[str] = Field(
        default=None,
        serialization_alias="custodyCountry",  # noqa: WPS226
    )
    account_number: Optional[str] = Field(
        default=None, serialization_alias="accountNumber"
    )

    @model_validator(mode="after")
    def _check_order_type_fields(self) -> OrderRequest:
        for field in _ORDER_TYPE_REQUIRED_FIELDS.get(self.model, ()):
            if getattr(self, field) is None:
                raise ValueError(
                    f"{field} is required for {self.model.value} orders",
                )
        return self

    @model_validator(mode="after")
    def _check_sell_custody(self) -> OrderRequest:
        _check_sell_custody_country(self.direction, self.custody_country)
        return self


class RealtimeOrderRequest(BaseModel):
    """Input for realtime order calculation.

    Args:
        direction: Buy or sell.
        isin: Instrument ISIN.
        exchange: Exchange short code.
        units: Number of units / nominal amount.
        model: Order model (e.g. QUOTE). Omitted from the wire when None.
        custody_country: Required when direction is SELL.
    """

    direction: OrderDirection
    isin: str
    exchange: str
    units: float
    model: Optional[OrderModel] = None
    custody_country: Optional[str] = Field(
        default=None, serialization_alias="custodyCountry"
    )

    @model_validator(mode="after")
    def _check_sell_custody(self) -> RealtimeOrderRequest:
        _check_sell_custody_country(self.direction, self.custody_country)
        return self


# ---------------------------------------------------------------------------
# Response models (API → SDK user)
# ---------------------------------------------------------------------------


class Fee(BaseModel):
    """Fee breakdown returned by the calculation endpoint."""

    included_in_amount: Optional[bool] = Field(None, alias="includedInAmount")
    manually_calculated: Optional[bool] = Field(None, alias="manuallyCalculated")
    calculated_beforehand: Optional[bool] = Field(None, alias="calculatedBeforehand")
    transaction_fee_shortcode: Optional[str] = Field(
        None, alias="transactionFeeShortcode"
    )
    fee_type_id: Optional[str] = Field(None, alias="feeTypeId")
    fee_type_label: Optional[str] = Field(None, alias="feeTypeLabel")
    percentage_value: Optional[str] = Field(None, alias="percentageValue")
    fee_in_payment_currency: Optional[str] = Field(None, alias="feeInPaymentCurrency")
    fee_in_trade_currency: Optional[str] = Field(None, alias="feeInTradeCurrency")
    relevant_for_gross_trades: Optional[bool] = Field(
        None, alias="relevantForGrossTrades"
    )
    relevant_for_net_trades: Optional[bool] = Field(None, alias="relevantForNetTrades")
    export_type: Optional[str] = Field(None, alias="exportType")

    model_config = _POPULATE_BY_NAME


class CalculatedOrder(BaseModel):
    """Calculated order data returned by POST /orders/calculate/basic."""

    order_type: OrderModel = Field(alias="orderType")
    buying_power: str = Field(alias="buyingPower")
    isin: str
    security_identifier: str = Field(alias="securityIdentifier")
    depot_number: str = Field(alias="depotNumber")
    account_number_for_payment: str = Field(alias="accountNumberForPayment")
    exchange: str
    transaction_direction: OrderDirection = Field(alias="transactionDirection")
    exante_request_id: str = Field(alias="exanteRequestid")
    validity: ValidityType
    quotation: AssetQuotation
    custody_country: str = Field(alias="custodyCountry")
    trade_currency: str = Field(alias="tradeCurrency")
    numbers: float
    account_credit_limit: Optional[str] = Field(None, alias="accountCreditLimit")
    total_interest: Optional[str] = Field(None, alias="totalInterest")
    total_fee: Optional[str] = Field(None, alias="totalFee")
    last_price: Optional[str] = Field(None, alias="lastPrice")
    instrument_type: Optional[InstrumentType] = Field(None, alias="instrumentType")
    payment_currency: Optional[str] = Field(None, alias="paymentCurrency")
    order_state: Optional[OrderState] = Field(None, alias="orderState")
    settle_amount: Optional[str] = Field(None, alias="settleAmount")
    trade_date: Optional[str] = Field(None, alias="tradeDate")
    trade_amount: Optional[str] = Field(None, alias="tradeAmount")
    account_balance: Optional[str] = Field(None, alias="accountBalance")
    total_tax: Optional[str] = Field(None, alias="totalTax")
    value_date: Optional[str] = Field(None, alias="valueDate")
    limit: Optional[float] = None
    stop_limit: Optional[float] = Field(None, alias="stopLimit")
    trailing_stop: Optional[float] = Field(None, alias="trailingStop")
    trailing_stop_type: Optional[TrailingStopType] = Field(
        None, alias="trailingStopType"
    )
    validity_timestamp: Optional[str] = Field(None, alias="validityTimestamp")

    @field_validator("trailing_stop_type", mode="before")
    @classmethod
    def _coerce_undefined_trailing_stop_type(cls, raw_value: Any) -> Any:
        if raw_value == "UNDEFINED":
            return None
        return raw_value

    model_config = _POPULATE_BY_NAME


class CalculationResponse(BaseModel):
    """Response from POST /orders/calculate/basic."""

    order_data: CalculatedOrder = Field(alias="orderData")  # noqa: WPS226
    fees: list[Fee] = Field(default_factory=list)

    model_config = _POPULATE_BY_NAME


class CalculatedRealtimeOrder(BaseModel):
    """Calculated order data returned by POST /orders/calculate/realtime."""

    depot_number: str = Field(alias="depotNumber")
    account_number_for_payment: str = Field(alias="accountNumberForPayment")
    transaction_direction: OrderDirection = Field(alias="transactionDirection")
    isin: str
    security_identifier: str = Field(alias="securityIdentifier")
    custody_country: str = Field(alias="custodyCountry")
    exchange: str
    trade_currency: str = Field(alias="tradeCurrency")
    exante_request_id: str = Field(alias="exanteRequestid")
    buying_power: str = Field(alias="buyingPower")
    transaction_number: str = Field(alias="transactionNumber")
    numbers: float
    realtime_price: float = Field(alias="realtimePrice")
    quotation: AssetQuotation
    payment_currency: Optional[str] = Field(None, alias="paymentCurrency")
    total_interest: Optional[str] = Field(None, alias="totalInterest")
    total_fee: Optional[str] = Field(None, alias="totalFee")
    total_tax: Optional[str] = Field(None, alias="totalTax")
    account_balance: Optional[str] = Field(None, alias="accountBalance")
    account_credit_limit: Optional[str] = Field(None, alias="accountCreditLimit")
    settle_amount: Optional[str] = Field(None, alias="settleAmount")
    trade_amount: Optional[str] = Field(None, alias="tradeAmount")

    model_config = _POPULATE_BY_NAME


class CalculationRealtimeResponse(BaseModel):
    """Response from POST /orders/calculate/realtime."""

    order_data: CalculatedRealtimeOrder = Field(alias="orderData")
    fees: list[Fee] = Field(default_factory=list)

    model_config = _POPULATE_BY_NAME


# ---------------------------------------------------------------------------
# Create-endpoint wrappers
# ---------------------------------------------------------------------------


class CalculatedOrderRequest(BaseModel):
    """Request body for POST /orders/create/basic."""

    order_data: CalculatedOrder = Field(alias="orderData")

    model_config = _POPULATE_BY_NAME


class CalculatedRealtimeOrderRequest(BaseModel):
    """Request body for POST /orders/create/realtime."""

    order_data: CalculatedRealtimeOrder = Field(alias="orderData")
    customer_id: Optional[str] = Field(None, alias="customerId")

    model_config = _POPULATE_BY_NAME


# ---------------------------------------------------------------------------
# Order list models
# ---------------------------------------------------------------------------


class Order(BaseModel):
    """A single order returned by the order-flow endpoints.

    ``asset_quotation``, ``instrument_type``, ``status`` and
    ``validity_type`` are optional: the realtime-create endpoint
    (``place_realtime``) returns a leaner order object that omits them,
    while ``list``/``get``/``place`` carry them. The captured-responses
    corpus (``quote/buy/POST_place.json``) is the observed-reality
    record of that shape.

    ``exchange`` is optional against the vendor's swagger, which lists it
    in this schema's ``required`` block. Production omits the key entirely
    on depot bookings — custody movements the vendor files into the order
    collection, which never reached a venue and so have no exchange to
    report. Requiring it cost the caller every order sharing the page. The
    divergence is tracked with the vendor in #733 and recorded in
    ``docs/api_official/documentation_issues.md``; do not restore the
    requirement from the specification alone.
    """

    id: int
    number: str
    isin: str
    asset_name: str = Field(alias="assetName")
    asset_quotation: Optional[AssetQuotation] = Field(None, alias="assetQuotation")
    instrument_type: Optional[InstrumentType] = Field(None, alias="instrumentType")
    direction: OrderDirection
    exchange: Optional[str] = None
    units: float
    model: OrderModel
    status: Optional[OrderState] = None
    validity_type: Optional[ValidityType] = Field(None, alias="validityType")
    is_cancellable: bool = Field(alias="isCancellable")
    is_modifiable: bool = Field(alias="isModifiable")
    creation_date_time: str = Field(alias="creationDateTime")
    trade_currency: str = Field(alias="tradeCurrency")
    asset_short_code: Optional[str] = Field(None, alias="assetShortCode")
    limit: Optional[float] = None
    stop_limit: Optional[float] = Field(None, alias="stopLimit")
    trailing_stop: Optional[float] = Field(None, alias="trailingStop")
    trailing_stop_type: Optional[TrailingStopType] = Field(
        None, alias="trailingStopType"
    )
    stop_limit_price_trailed: Optional[float] = Field(
        None, alias="stopLimitPriceTrailed"
    )
    status_detail: Optional[StatusDetail] = Field(None, alias="statusDetail")
    validity_date_time: Optional[str] = Field(None, alias="validityDateTime")
    execution_price: Optional[float] = Field(None, alias="executionPrice")
    execution_date_time: Optional[str] = Field(None, alias="executionDateTime")
    partial_execution: Optional[bool] = Field(None, alias="partialExecution")
    partial_execution_number: Optional[int] = Field(
        None, alias="partialExecutionNumber"
    )
    sum_of_partial_executions: Optional[int] = Field(
        None, alias="sumOfPartialExecutions"
    )
    fee: Optional[float] = None
    partial_execution_summary_entry: Optional[bool] = Field(
        None, alias="partialExecutionSummaryEntry"
    )
    partial_execution_orders: list[Order] = Field(
        default_factory=list, alias="partialExecutionOrders"
    )

    model_config = _POPULATE_BY_NAME


class _OrderListBase(BaseModel):
    """Common shape for paginated order-list responses."""

    items: list[Order]  # noqa: WPS110
    size: int
    total: Optional[int] = None

    model_config = _POPULATE_BY_NAME


class Orders(_OrderListBase):
    """Paginated list of orders (V1 response, no partial-execution summaries)."""


class OrdersV2(_OrderListBase):
    """Paginated list of orders (V2 response, with partial-execution summaries)."""

    partial_execution_summaries: Optional[dict[str, Order]] = Field(
        None, alias="partialExecutionSummaries"
    )

"""Pydantic models for the Order Modifications API endpoints."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from smartbroker_plus_api._models._common import (
    ModificationRequestStatus,
    OrderModel,
    TrailingStopType,
    ValidityType,
)
from smartbroker_plus_api._models._orders import Order

_POPULATE_BY_NAME = ConfigDict(populate_by_name=True)


class ModificationValues(BaseModel):
    """Modifiable order fields — base for response and request models.

    Alias names match vendor API 1:1.
    """

    model: Optional[OrderModel] = None
    limit: Optional[float] = None
    stop_limit: Optional[float] = Field(
        default=None,
        alias="stopLimit",  # noqa: WPS226
    )
    trailing_stop: Optional[float] = Field(
        default=None,
        alias="trailingStop",  # noqa: WPS226
    )
    trailing_stop_type: Optional[TrailingStopType] = Field(
        default=None,
        alias="trailingStopType",  # noqa: WPS226
    )
    validity_type: Optional[ValidityType] = Field(
        default=None,
        alias="validityType",  # noqa: WPS226
    )
    validity_date_time: Optional[str] = Field(
        default=None,
        alias="validityDateTime",  # noqa: WPS226
    )

    model_config = _POPULATE_BY_NAME


class ModificationCapabilities(BaseModel):
    """Boolean flags and allowed lists describing what can be modified on an order."""

    can_change_model: Optional[bool] = Field(default=None, alias="canChangeModel")
    can_change_limit: Optional[bool] = Field(default=None, alias="canChangeLimit")
    can_change_stop_limit: Optional[bool] = Field(
        default=None, alias="canChangeStopLimit"
    )
    can_change_trailing_stop: Optional[bool] = Field(
        default=None, alias="canChangeTrailingStop"
    )
    can_change_validity_date_time: Optional[bool] = Field(
        default=None, alias="canChangeValidityDateTime"
    )
    allowed_order_models: list[OrderModel] = Field(
        default_factory=list, alias="allowedOrderModels"
    )
    allowed_validity_types: list[ValidityType] = Field(
        default_factory=list, alias="allowedValidityTypes"
    )
    allowed_trailing_stop_types: list[TrailingStopType] = Field(
        default_factory=list, alias="allowedTrailingStopTypes"
    )

    model_config = _POPULATE_BY_NAME


class ModificationProperties(BaseModel):
    """Response from GET /orders/{id}/modification-properties."""

    order_data: Order = Field(alias="orderData")  # noqa: WPS226
    current_values: ModificationValues = Field(alias="currentValues")
    capabilities: ModificationCapabilities

    model_config = _POPULATE_BY_NAME


class ModificationCalculationRequest(BaseModel):
    """Request body for POST /orders/{id}/calculate-modification."""

    order_data: Order = Field(serialization_alias="orderData")
    model: Optional[OrderModel] = None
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

    model_config = ConfigDict(populate_by_name=True)


class CalculatedModificationValues(ModificationValues):
    """Response from calculate-modification — adds exante request ID."""

    exante_request_id: Optional[str] = Field(
        default=None,
        alias="exanteRequestid",  # noqa: WPS226
    )


class CalculatedModificationValuesResponse(BaseModel):
    """Response wrapper from POST /orders/{id}/calculate-modification."""

    modification_values: CalculatedModificationValues = Field(
        alias="modificationValues"
    )

    model_config = _POPULATE_BY_NAME


class ModificationHistoryEntry(ModificationValues):
    """A single modification request in the order's history."""

    id: Optional[int] = None
    request_number: Optional[str] = Field(default=None, alias="requestNumber")
    created_on: Optional[str] = Field(default=None, alias="createdOn")
    modified_on: Optional[str] = Field(default=None, alias="modifiedOn")
    status: Optional[ModificationRequestStatus] = None


class ModificationHistory(BaseModel):
    """Response from GET /orders/{id}/modification-history."""

    order_data: Order = Field(alias="orderData")  # noqa: WPS226
    modification_history: list[ModificationHistoryEntry] = Field(
        alias="modificationHistory"
    )

    model_config = _POPULATE_BY_NAME


class ModificationRequest(BaseModel):
    """Request payload for modify_order — assembles all three components.

    Combines the current order data, the calculated modification values (which
    carry the exante request ID required by the vendor), and the new field
    values to apply.
    """

    order_data: Order
    calculated: CalculatedModificationValues
    modification_values: ModificationValues

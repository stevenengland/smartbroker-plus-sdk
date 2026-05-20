"""Pydantic models for the Exchange Mapping API endpoints."""

from pydantic import BaseModel, ConfigDict, Field

_POPULATE_BY_NAME = ConfigDict(populate_by_name=True)


class ExchangeMapping(BaseModel):
    """A single exchange mapping entry."""

    coperitus_naming: str = Field(alias="coperitusNaming")
    ariva_naming: str = Field(alias="arivaNaming")
    name: str

    model_config = _POPULATE_BY_NAME


class ExchangeMappingList(BaseModel):
    """Wrapper returned by the exchangeMappingList endpoint."""

    entries: list[ExchangeMapping] = Field(alias="exchangeMappingEntries")

    model_config = _POPULATE_BY_NAME

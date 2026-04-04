"""Pydantic models for the Portfolios API endpoint."""

from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

_POPULATE_BY_NAME = ConfigDict(populate_by_name=True)


class PortfolioType(str, Enum):
    """Type of portfolio as returned by the vendor API."""

    TRADING = "TRADING"
    INTEREST = "INTEREST"


class RestAccount(BaseModel):
    """Cash/settlement account within a portfolio."""

    account_id: Optional[str] = Field(None, alias="accountId")
    iban: Optional[str] = None
    account_currency: Optional[str] = Field(None, alias="accountCurrency")
    buying_power: Optional[float] = Field(None, alias="buyingPower")
    balance: Optional[float] = None
    account_name: Optional[str] = Field(None, alias="accountName")

    model_config = _POPULATE_BY_NAME


class SecurityAccount(BaseModel):
    """Securities account within a portfolio."""

    account_number: Optional[str] = Field(None, alias="accountNumber")
    account_currency: Optional[str] = Field(None, alias="accountCurrency")
    market_value: Optional[float] = Field(None, alias="marketValue")
    cost_value: Optional[float] = Field(None, alias="costValue")
    abs_change: Optional[float] = Field(None, alias="absChange")
    rel_change: Optional[float] = Field(None, alias="relChange")
    abs_change_day: Optional[float] = Field(None, alias="absChangeDay")
    rel_change_day: Optional[float] = Field(None, alias="relChangeDay")

    model_config = _POPULATE_BY_NAME


class CryptoAccount(BaseModel):
    """Crypto account within a portfolio."""

    account_number: Optional[str] = Field(None, alias="accountNumber")
    account_currency: Optional[str] = Field(None, alias="accountCurrency")
    market_value: Optional[float] = Field(None, alias="marketValue")
    cost_value: Optional[float] = Field(None, alias="costValue")
    abs_change: Optional[float] = Field(None, alias="absChange")
    rel_change: Optional[float] = Field(None, alias="relChange")
    abs_change_day: Optional[float] = Field(None, alias="absChangeDay")
    rel_change_day: Optional[float] = Field(None, alias="relChangeDay")

    model_config = _POPULATE_BY_NAME


class Portfolio(BaseModel):
    """Customer portfolio with nested account details."""

    id: str
    first_name: str = Field(alias="firstName")
    last_name: str = Field(alias="lastName")
    portfolio_name: str = Field(alias="portfolioName")
    currency: str
    total_value: Optional[float] = Field(None, alias="value")
    total_buying_power: Optional[float] = Field(None, alias="totalBuyingPower")
    abs_change: Optional[float] = Field(None, alias="absChange")
    rel_change: Optional[float] = Field(None, alias="relChange")
    abs_change_day: Optional[float] = Field(None, alias="absChangeDay")
    rel_change_day: Optional[float] = Field(None, alias="relChangeDay")
    portfolio_type: PortfolioType = Field(alias="portfolioType")
    trading_allowed: bool = Field(alias="tradingAllowed")
    accounts: list[RestAccount] = Field(default_factory=list)
    crypto_accounts: list[CryptoAccount] = Field(
        default_factory=list,
        alias="cryptoAccounts",
    )
    security_accounts: list[SecurityAccount] = Field(
        default_factory=list,
        alias="securityAccounts",
    )

    model_config = _POPULATE_BY_NAME

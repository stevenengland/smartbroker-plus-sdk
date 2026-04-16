"""Shared enums and models used across SDK modules."""

from enum import Enum
from typing import Generic, Optional, TypeVar

from pydantic import BaseModel


class OrderDirection(str, Enum):
    """Direction of an order or transaction."""

    BUY = "BUY"
    SELL = "SELL"
    PAYINGOFF = "PAYINGOFF"
    PAYINGIN = "PAYINGIN"
    PAYINGOFF_CASH = "PAYINGOFF_CASH"
    PAYINGIN_CASH = "PAYINGIN_CASH"
    STANDINGORDER = "STANDINGORDER"
    MONEYTRANSFER = "MONEYTRANSFER"
    ENTERINTOSECACCOUNT = "ENTERINTOSECACCOUNT"
    TAKEOFFSECACCOUNT = "TAKEOFFSECACCOUNT"
    BUY_SAVINGSPLAN = "BUY_SAVINGSPLAN"
    SELL_WITHDRAWALPLAN = "SELL_WITHDRAWALPLAN"
    CURRENCYEXCHANGE = "CURRENCYEXCHANGE"
    INTEREST = "INTEREST"
    INTEREST_INVESTMENT = "INTEREST_INVESTMENT"
    DEBITENTRY = "DEBITENTRY"
    CREDITENTRY = "CREDITENTRY"
    INVESTMENT = "INVESTMENT"
    DISTRIBUTION = "DISTRIBUTION"
    CUSTODIANFEEAVT = "CUSTODIANFEEAVT"
    ACCOUNTCHARGE = "ACCOUNTCHARGE"
    SUBSCRIPTION = "SUBSCRIPTION"
    EXTENSION = "EXTENSION"
    PREMATURETERMINATION = "PREMATURETERMINATION"
    TERMINATION = "TERMINATION"
    MATURITY = "MATURITY"
    MATURITY_INVESTMENT = "MATURITY_INVESTMENT"
    IMMEDIATEMONEYTRANSFER = "IMMEDIATEMONEYTRANSFER"
    EARNINGS = "EARNINGS"
    ACCOUNTBALANCING = "ACCOUNTBALANCING"
    CREDITADJUSTMENTPOSTING = "CREDITADJUSTMENTPOSTING"
    DEBITADJUSTMENTPOSTING = "DEBITADJUSTMENTPOSTING"
    DEBITADVICE = "DEBITADVICE"
    INTDEBITADVICE = "INTDEBITADVICE"
    INTDEBITENTRY = "INTDEBITENTRY"
    INTDATEDEBITENTRY = "INTDATEDEBITENTRY"
    DATEMONEYTRANSFER = "DATEMONEYTRANSFER"
    INTMONEYTRANSFER = "INTMONEYTRANSFER"
    INTCREDITENTRY = "INTCREDITENTRY"
    INTDATEMONEYTRANSFER = "INTDATEMONEYTRANSFER"
    INTDATECREDITENTRY = "INTDATECREDITENTRY"
    EXTBOOKING_DEBITENTRY = "EXTBOOKING_DEBITENTRY"
    EXTBOOKING_CREDITENTRY = "EXTBOOKING_CREDITENTRY"
    MONEYTRANSFERCREDITENTRY = "MONEYTRANSFERCREDITENTRY"
    ACCOUNTFEE = "ACCOUNTFEE"
    INSTRUCTION = "INSTRUCTION"
    SECURITYTRANSFER = "SECURITYTRANSFER"
    FORWARDCURRENCYDEAL = "FORWARDCURRENCYDEAL"
    FOREIGNMONEYTRANSFER = "FOREIGNMONEYTRANSFER"
    FOREIGNDATEMONEYTRANSFER = "FOREIGNDATEMONEYTRANSFER"
    FOREIGNIMMEDIATEMONEYTRANS = "FOREIGNIMMEDIATEMONEYTRANS"
    PREMATURE_PARTIAL_TERMINAT = "PREMATURE_PARTIAL_TERMINAT"
    BUYPREPAIDPACKAGE = "BUYPREPAIDPACKAGE"
    SEPAMONEYTRANSFER = "SEPAMONEYTRANSFER"
    SEPADATEMONEYTRANSFER = "SEPADATEMONEYTRANSFER"
    SEPACREDITENTRY = "SEPACREDITENTRY"
    TAXCREDIT = "TAXCREDIT"
    TAXCHARGE = "TAXCHARGE"
    SEPASTANDINGORDER = "SEPASTANDINGORDER"
    SEPADEBITADVICE = "SEPADEBITADVICE"
    SEPADEBITENTRY = "SEPADEBITENTRY"
    FOREXCREDITENTRY = "FOREXCREDITENTRY"
    FOREXDEBITENTRY = "FOREXDEBITENTRY"
    FOREXMARGINCREDITENTRY = "FOREXMARGINCREDITENTRY"
    FOREXMARGINDEBITENTRY = "FOREXMARGINDEBITENTRY"
    SUBSCRIPTIONFEE = "SUBSCRIPTIONFEE"
    BUY_REINVESTMENT = "BUY_REINVESTMENT"


class OrderModel(str, Enum):
    """Order type/model."""

    MARKET = "MARKET"
    LIMIT = "LIMIT"
    STOP_MARKET = "STOP_MARKET"
    STOP_LIMIT = "STOP_LIMIT"
    TRAILING_STOP_LOSS = "TRAILING_STOP_LOSS"
    ONE_CANCELS_THE_OTHER = "ONE_CANCELS_THE_OTHER"


class ValidityType(str, Enum):
    """Order validity period."""

    GOOD_FOR_THE_DAY = "GOOD_FOR_THE_DAY"
    GOOD_THIS_MONTH = "GOOD_THIS_MONTH"
    GOOD_THIS_MONTH_PLUS_ONE = "GOOD_THIS_MONTH_PLUS_ONE"
    GOOD_TILL_CANCELLED = "GOOD_TILL_CANCELLED"
    GOOD_FOR_DATE = "GOOD_FOR_DATE"


class InstrumentType(str, Enum):
    """Financial instrument type."""

    SHARE = "SHARE"
    BOND = "BOND"
    STOCKRIGHT = "STOCKRIGHT"
    PARTICIPATIONCERTIFICATE = "PARTICIPATIONCERTIFICATE"
    INVESTMENTFUND = "INVESTMENTFUND"
    WARRANT = "WARRANT"
    CERTIFICATE = "CERTIFICATE"
    CRYPTO = "CRYPTO"


class AssetQuotation(str, Enum):
    """How the asset price is quoted."""

    UNIT = "UNIT"
    PERCENTAGE = "PERCENTAGE"
    BASE_POINT = "BASE_POINT"


class OrderState(str, Enum):
    """Current state of an order."""

    OPEN = "OPEN"
    EXECUTED = "EXECUTED"
    CANCELLED = "CANCELLED"


class TrailingStopType(str, Enum):
    """Trailing stop calculation type."""

    PERCENTAGE = "PERCENTAGE"
    ABSOLUTE = "ABSOLUTE"


class StatusDetail(str, Enum):
    """Detail status for an order, e.g. pending cancellation."""

    CANCELLATION_REQUESTED = "CANCELLATION_REQUESTED"


class SortDirection(str, Enum):
    """Sort direction for paginated queries."""

    ASC = "ASC"
    DESC = "DESC"


class OrderDirectionFilter(str, Enum):
    """Filter for order direction on list endpoints."""

    BUY = "BUY"
    SELL = "SELL"
    ALL = "ALL"


class ApiVersion(str, Enum):
    """API version for versioned endpoints."""

    V1 = "v1"
    V2 = "v2"


class ModificationRequestStatus(str, Enum):
    """Status of an order modification request."""

    ALL = "ALL"
    UNDEFINED = "UNDEFINED"
    ACTIVE = "ACTIVE"
    OPEN = "OPEN"
    CANCELLEDUNDERRESERVE = "CANCELLEDUNDERRESERVE"
    CANCELLED = "CANCELLED"
    DELETED = "DELETED"
    PROCESSED = "PROCESSED"
    REFUSED = "REFUSED"
    OBSOLETE = "OBSOLETE"


class ProblemDetail(BaseModel):
    """RFC 9457 Problem Detail for HTTP API error responses."""

    type: Optional[str] = None
    title: Optional[str] = None
    status: int
    detail: Optional[str] = None
    instance: Optional[str] = None
    properties: Optional[dict[str, object]] = None

    @property
    def message_key(self) -> Optional[str]:
        """Extract the vendor-specific messageKey from properties."""
        if self.properties is None:
            return None
        raw = self.properties.get("messageKey")
        if isinstance(raw, str):
            return raw
        return None


class PaginationParams(BaseModel):
    """Request-side pagination parameters for list endpoints."""

    page_offset: Optional[int] = None
    page_size: Optional[int] = None


ItemT = TypeVar("ItemT")


class PaginatedResponse(BaseModel, Generic[ItemT]):
    """Response wrapper for paginated list endpoints.

    Matches the vendor API pattern used by Orders and Positions responses.
    """

    items: list[ItemT]  # noqa: WPS110
    size: int
    total: int

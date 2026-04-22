"""Tests for shared enums and models in models/common."""

from enum import Enum

import pytest

from smartbroker_plus_api import (
    AssetQuotation,
    InstrumentType,
    OrderDirection,
    OrderModel,
    OrderState,
    PaginatedResponse,
    PaginationParams,
    SortDirection,
)
from smartbroker_plus_api import TrailingStopType, TransactionType, ValidityType

_ENUM_EXPECTED_VALUES = (
    pytest.param(
        OrderDirection,
        {
            "BUY",
            "SELL",
            "PAYINGOFF",
            "PAYINGIN",
            "PAYINGOFF_CASH",
            "PAYINGIN_CASH",
            "STANDINGORDER",
            "MONEYTRANSFER",
            "ENTERINTOSECACCOUNT",
            "TAKEOFFSECACCOUNT",
            "BUY_SAVINGSPLAN",
            "SELL_WITHDRAWALPLAN",
            "CURRENCYEXCHANGE",
            "INTEREST",
            "INTEREST_INVESTMENT",
            "DEBITENTRY",
            "CREDITENTRY",
            "INVESTMENT",
            "DISTRIBUTION",
            "CUSTODIANFEEAVT",
            "ACCOUNTCHARGE",
            "SUBSCRIPTION",
            "EXTENSION",
            "PREMATURETERMINATION",
            "TERMINATION",
            "MATURITY",
            "MATURITY_INVESTMENT",
            "IMMEDIATEMONEYTRANSFER",
            "EARNINGS",
            "ACCOUNTBALANCING",
            "CREDITADJUSTMENTPOSTING",
            "DEBITADJUSTMENTPOSTING",
            "DEBITADVICE",
            "INTDEBITADVICE",
            "INTDEBITENTRY",
            "INTDATEDEBITENTRY",
            "DATEMONEYTRANSFER",
            "INTMONEYTRANSFER",
            "INTCREDITENTRY",
            "INTDATEMONEYTRANSFER",
            "INTDATECREDITENTRY",
            "EXTBOOKING_DEBITENTRY",
            "EXTBOOKING_CREDITENTRY",
            "MONEYTRANSFERCREDITENTRY",
            "ACCOUNTFEE",
            "INSTRUCTION",
            "SECURITYTRANSFER",
            "FORWARDCURRENCYDEAL",
            "FOREIGNMONEYTRANSFER",
            "FOREIGNDATEMONEYTRANSFER",
            "FOREIGNIMMEDIATEMONEYTRANS",
            "PREMATURE_PARTIAL_TERMINAT",
            "BUYPREPAIDPACKAGE",
            "SEPAMONEYTRANSFER",
            "SEPADATEMONEYTRANSFER",
            "SEPACREDITENTRY",
            "TAXCREDIT",
            "TAXCHARGE",
            "SEPASTANDINGORDER",
            "SEPADEBITADVICE",
            "SEPADEBITENTRY",
            "FOREXCREDITENTRY",
            "FOREXDEBITENTRY",
            "FOREXMARGINCREDITENTRY",
            "FOREXMARGINDEBITENTRY",
            "SUBSCRIPTIONFEE",
            "BUY_REINVESTMENT",
        },
        id="OrderDirection",
    ),
    pytest.param(
        OrderModel,
        {
            "MARKET",
            "LIMIT",
            "STOP_MARKET",
            "STOP_LIMIT",
            "TRAILING_STOP_LOSS",
            "ONE_CANCELS_THE_OTHER",
        },
        id="OrderModel",
    ),
    pytest.param(
        ValidityType,
        {
            "GOOD_FOR_THE_DAY",
            "GOOD_THIS_MONTH",
            "GOOD_THIS_MONTH_PLUS_ONE",
            "GOOD_TILL_CANCELLED",
            "GOOD_FOR_DATE",
        },
        id="ValidityType",
    ),
    pytest.param(
        InstrumentType,
        {
            "SHARE",
            "BOND",
            "STOCKRIGHT",
            "PARTICIPATIONCERTIFICATE",
            "INVESTMENTFUND",
            "WARRANT",
            "CERTIFICATE",
            "CRYPTO",
        },
        id="InstrumentType",
    ),
    pytest.param(
        AssetQuotation,
        {"UNIT", "PERCENTAGE", "BASE_POINT"},
        id="AssetQuotation",
    ),
    pytest.param(
        OrderState,
        {"OPEN", "EXECUTED", "CANCELLED"},
        id="OrderState",
    ),
    pytest.param(
        TrailingStopType,
        {"PERCENTAGE", "ABSOLUTE"},
        id="TrailingStopType",
    ),
    pytest.param(
        SortDirection,
        {"ASC", "DESC"},
        id="SortDirection",
    ),
    pytest.param(
        TransactionType,
        {
            "UNDEFINED",
            "ALL",
            "BUY",
            "SELL",
            "PAYINGOFF",
            "PAYINGIN",
            "PAYINGOFF_CASH",
            "PAYINGIN_CASH",
            "STANDINGORDER",
            "MONEYTRANSFER",
            "ENTERINTOSECACCOUNT",
            "TAKEOFFSECACCOUNT",
            "BUY_SAVINGSPLAN",
            "SELL_WITHDRAWALPLAN",
            "CURRENCYEXCHANGE",
            "INTEREST",
            "INTEREST_INVESTMENT",
            "DEBITENTRY",
            "CREDITENTRY",
            "INVESTMENT",
            "DISTRIBUTION",
            "CUSTODIANFEEAVT",
            "ACCOUNTCHARGE",
            "SUBSCRIPTION",
            "EXTENSION",
            "PREMATURETERMINATION",
            "TERMINATION",
            "MATURITY",
            "MATURITY_INVESTMENT",
            "IMMEDIATEMONEYTRANSFER",
            "EARNINGS",
            "ACCOUNTBALANCING",
            "CREDITADJUSTMENTPOSTING",
            "DEBITADJUSTMENTPOSTING",
            "DEBITADVICE",
            "INTDEBITADVICE",
            "INTDEBITENTRY",
            "INTDATEDEBITENTRY",
            "DATEMONEYTRANSFER",
            "INTMONEYTRANSFER",
            "INTCREDITENTRY",
            "INTDATEMONEYTRANSFER",
            "INTDATECREDITENTRY",
            "EXTBOOKING_DEBITENTRY",
            "EXTBOOKING_CREDITENTRY",
            "MONEYTRANSFERCREDITENTRY",
            "ACCOUNTFEE",
            "INSTRUCTION",
            "SECURITYTRANSFER",
            "FORWARDCURRENCYDEAL",
            "FOREIGNMONEYTRANSFER",
            "FOREIGNDATEMONEYTRANSFER",
            "FOREIGNIMMEDIATEMONEYTRANS",
            "PREMATURE_PARTIAL_TERMINAT",
            "BUYPREPAIDPACKAGE",
            "SEPAMONEYTRANSFER",
            "SEPADATEMONEYTRANSFER",
            "SEPACREDITENTRY",
            "TAXCREDIT",
            "TAXCHARGE",
            "SEPASTANDINGORDER",
            "SEPADEBITADVICE",
            "SEPADEBITENTRY",
            "FOREXCREDITENTRY",
            "FOREXDEBITENTRY",
            "FOREXMARGINCREDITENTRY",
            "FOREXMARGINDEBITENTRY",
            "SUBSCRIPTIONFEE",
            "BUY_REINVESTMENT",
            "SEPADEBITADVICE_INSTANT",
            "SEPACREDITENTRY_INSTANT",
            "BUY_CUSTOMERBONUS",
        },
        id="TransactionType",
    ),
)


class TestEnumValues:
    @pytest.mark.parametrize(("enum_class", "expected"), _ENUM_EXPECTED_VALUES)
    def test_has_all_api_values(
        self, enum_class: type[Enum], expected: set[str]
    ) -> None:
        actual = {member.value for member in enum_class}
        assert actual == expected

    def test_order_direction_has_buy_and_sell(self) -> None:
        assert OrderDirection.BUY.value == "BUY"
        assert OrderDirection.SELL.value == "SELL"


class TestPaginationParams:
    def test_defaults_to_none(self) -> None:
        params = PaginationParams()

        assert params.page_offset is None
        assert params.page_size is None

    def test_accepts_explicit_values(self) -> None:
        params = PaginationParams(page_offset=2, page_size=25)

        assert params.page_offset == 2
        assert params.page_size == 25

    def test_round_trip_serialization(self) -> None:
        raw = {"page_offset": 0, "page_size": 50}
        params = PaginationParams.model_validate(raw)
        serialized = params.model_dump(exclude_none=True)

        assert serialized == raw

    def test_serialization_excludes_none_fields(self) -> None:
        params = PaginationParams()
        serialized = params.model_dump(exclude_none=True)

        assert serialized == {}


class TestPaginatedResponse:
    def test_deserializes_response_with_items(self) -> None:
        raw = {"items": [{"id": "1"}, {"id": "2"}], "size": 2, "total": 10}
        response = PaginatedResponse[dict[str, str]].model_validate(raw)

        assert len(response.items) == 2
        assert response.size == 2
        assert response.total == 10

    def test_empty_items_list(self) -> None:
        raw = {"items": [], "size": 0, "total": 0}
        response = PaginatedResponse[dict[str, str]].model_validate(raw)

        assert response.items == []
        assert response.size == 0
        assert response.total == 0

    def test_round_trip_serialization(self) -> None:
        raw = {"items": [{"key": "value"}], "size": 1, "total": 100}
        response = PaginatedResponse[dict[str, str]].model_validate(raw)
        serialized = response.model_dump()

        assert serialized == raw

    def test_generic_type_parameter(self) -> None:
        raw = {"items": [1, 2, 3], "size": 3, "total": 3}
        response = PaginatedResponse[int].model_validate(raw)

        assert response.items == [1, 2, 3]


def test_order_state_scope_has_expected_members() -> None:
    from smartbroker_plus_api._models._common import OrderStateScope

    assert OrderStateScope.OPEN.value == "open"
    assert OrderStateScope.EXECUTED.value == "executed"
    assert OrderStateScope.ALL.value == "all"
    assert {member.value for member in OrderStateScope} == {"open", "executed", "all"}

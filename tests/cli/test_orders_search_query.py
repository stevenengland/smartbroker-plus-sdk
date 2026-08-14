"""Tests for the pure orders-search query parser."""

from datetime import date

import pytest
import typer

from smartbroker_plus_sdk._cli._orders_search_query import (
    SearchPlan,
    parse_search_query,
)
from smartbroker_plus_sdk import (
    AssetQuotation,
    InstrumentType,
    OrderDirection,
    OrderModel,
    OrderState,
    ValidityType,
)
from smartbroker_plus_sdk import Order


def _order(**overrides: object) -> Order:
    data: dict[str, object] = {
        "id": 1,
        "number": "ORD0001",
        "isin": "US67066G1040",
        "assetName": "NVIDIA Corp",
        "assetQuotation": AssetQuotation.UNIT,
        "instrumentType": InstrumentType.SHARE,
        "direction": OrderDirection.BUY,
        "exchange": "NAD",
        "units": 10.0,
        "model": OrderModel.MARKET,
        "status": OrderState.OPEN,
        "validityType": ValidityType.GOOD_FOR_THE_DAY,
        "isCancellable": True,
        "isModifiable": True,
        "creationDateTime": "2024-06-15T10:00:00Z",
        "tradeCurrency": "EUR",
    }
    data.update(overrides)
    return Order.model_validate(data)


def _matches(plan: SearchPlan, order: Order) -> bool:
    return all(predicate(order) for predicate in plan.predicates)


def test_isin_equality_pushes_down_to_server_filters() -> None:
    plan = parse_search_query(["isin=US67066G1040"])

    assert plan.server_filters.isin == "US67066G1040"


def test_status_equality_pushes_down_as_order_state() -> None:
    plan = parse_search_query(["status=OPEN"])

    assert plan.server_filters.order_states == [OrderState.OPEN]


def test_status_matches_case_insensitively() -> None:
    plan = parse_search_query(["status=open"])

    assert plan.server_filters.order_states == [OrderState.OPEN]


def test_direction_equality_pushes_down() -> None:
    plan = parse_search_query(["direction=sell"])

    assert plan.server_filters.order_direction.value == "SELL"


def test_number_and_exchange_push_down() -> None:
    plan = parse_search_query(["number=ORD0042", "exchange=NAD"])

    assert plan.server_filters.number == "ORD0042"
    assert plan.server_filters.exchange == "NAD"


def test_creation_date_range_pushes_down_as_from_and_to() -> None:
    plan = parse_search_query(
        ["creation_date_time>=2024-01-01", "creation_date_time<=2024-12-31"]
    )

    assert plan.server_filters.from_date == date(2024, 1, 1)
    assert plan.server_filters.to_date == date(2024, 12, 31)


def test_creation_date_equality_pins_from_and_to_to_same_day() -> None:
    plan = parse_search_query(["creation_date_time=2024-06-15"])

    assert plan.server_filters.from_date == date(2024, 6, 15)
    assert plan.server_filters.to_date == date(2024, 6, 15)


def test_id_is_a_client_side_predicate_not_a_server_filter() -> None:
    plan = parse_search_query(["id=7"])

    assert _matches(plan, _order(id=7))
    assert not _matches(plan, _order(id=8))


def test_units_range_is_a_client_side_predicate() -> None:
    plan = parse_search_query(["units>=10"])

    assert _matches(plan, _order(units=10.0))
    assert _matches(plan, _order(units=25.0))
    assert not _matches(plan, _order(units=5.0))


def test_asset_name_substring_is_case_insensitive_client_predicate() -> None:
    plan = parse_search_query(["asset_name~nvidia"])

    assert _matches(plan, _order(assetName="NVIDIA Corp"))
    assert not _matches(plan, _order(assetName="Apple Inc"))


def test_model_enum_predicate_matches_case_insensitively() -> None:
    plan = parse_search_query(["model=market"])

    assert _matches(plan, _order(model=OrderModel.MARKET))
    assert not _matches(plan, _order(model=OrderModel.LIMIT))


def test_unknown_key_raises_usage_error() -> None:
    with pytest.raises(typer.BadParameter):
        parse_search_query(["bogus=1"])


def test_operator_not_allowed_for_field_type_raises_usage_error() -> None:
    with pytest.raises(typer.BadParameter):
        parse_search_query(["units~10"])


def test_malformed_token_without_operator_raises_usage_error() -> None:
    with pytest.raises(typer.BadParameter):
        parse_search_query(["justakey"])


def test_repeated_key_raises_usage_error() -> None:
    with pytest.raises(typer.BadParameter):
        parse_search_query(["isin=A", "isin=B"])


def test_repeated_range_bound_with_same_operator_raises_usage_error() -> None:
    with pytest.raises(typer.BadParameter):
        parse_search_query(
            ["creation_date_time>=2024-01-01", "creation_date_time>=2024-02-01"]
        )


def test_invalid_enum_value_raises_usage_error() -> None:
    with pytest.raises(typer.BadParameter):
        parse_search_query(["status=NOPE"])


def test_invalid_date_value_raises_usage_error() -> None:
    with pytest.raises(typer.BadParameter):
        parse_search_query(["creation_date_time>=15-06-2024"])


def test_non_numeric_value_for_numeric_key_raises_usage_error() -> None:
    with pytest.raises(typer.BadParameter):
        parse_search_query(["units>=abc"])


def test_substring_value_containing_equals_is_kept_whole() -> None:
    plan = parse_search_query(["isin~A=B"])
    assert plan.server_filters.isin == "A=B"


def test_substring_predicate_matches_a_value_containing_equals() -> None:
    plan = parse_search_query(["asset_name~A=B"])
    assert _matches(plan, _order(assetName="xA=Bx"))
    assert not _matches(plan, _order(assetName="xAB x"))


@pytest.mark.parametrize(
    ("token", "expected_isin", "expected_number", "expected_from"),
    [
        ("number=ABC", None, "ABC", None),
        ("creation_date_time>=2024-01-01", None, None, date(2024, 1, 1)),
        ("isin~DE000", "DE000", None, None),
    ],
)
def test_existing_tokens_keep_their_key_operator_and_value(
    token: str,
    expected_isin: str | None,
    expected_number: str | None,
    expected_from: date | None,
) -> None:
    filters = parse_search_query([token]).server_filters
    assert filters.isin == expected_isin
    assert filters.number == expected_number
    assert filters.from_date == expected_from

"""Tests for the orders-search key registry."""

from smartbroker_plus_sdk._cli._orders_search_registry import (
    SEARCH_KEYS,
    SearchKeyType,
    search_key,
)


def test_every_order_field_key_is_registered() -> None:
    expected = {
        "id",
        "number",
        "isin",
        "asset_name",
        "exchange",
        "status",
        "direction",
        "model",
        "units",
        "creation_date_time",
    }

    assert set(SEARCH_KEYS) == expected


def test_pushdown_keys_are_marked_server_side() -> None:
    pushdown = {name for name, spec in SEARCH_KEYS.items() if spec.pushdown}

    assert pushdown == {
        "number",
        "isin",
        "exchange",
        "direction",
        "status",
        "creation_date_time",
    }


def test_client_only_keys_are_not_pushdown() -> None:
    for name in ("id", "asset_name", "model", "units"):
        assert SEARCH_KEYS[name].pushdown is False


def test_text_keys_allow_equality_and_substring() -> None:
    spec = SEARCH_KEYS["isin"]

    assert spec.key_type is SearchKeyType.TEXT
    assert spec.allows("=")
    assert spec.allows("~")
    assert not spec.allows(">=")


def test_numeric_keys_allow_equality_and_range() -> None:
    spec = SEARCH_KEYS["units"]

    assert spec.key_type is SearchKeyType.NUMERIC
    assert spec.allows("=")
    assert spec.allows(">=")
    assert spec.allows("<=")
    assert not spec.allows("~")


def test_date_keys_allow_equality_and_range() -> None:
    spec = SEARCH_KEYS["creation_date_time"]

    assert spec.key_type is SearchKeyType.DATE
    assert spec.allows("=")
    assert spec.allows(">=")
    assert spec.allows("<=")
    assert not spec.allows("~")


def test_enum_keys_allow_equality_only() -> None:
    for name in ("status", "direction", "model"):
        spec = SEARCH_KEYS[name]
        assert spec.key_type is SearchKeyType.ENUM
        assert spec.allows("=")
        assert not spec.allows("~")
        assert not spec.allows(">=")


def test_search_key_unknown_returns_none() -> None:
    assert search_key("nonsense") is None

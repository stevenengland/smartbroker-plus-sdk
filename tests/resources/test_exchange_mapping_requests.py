"""Unit tests for the exchange mapping request builder."""

from smartbroker_plus_sdk._models._exchange_mapping import ExchangeMappingList
from smartbroker_plus_sdk._resources._exchange_mapping_requests import (
    build_list_request,
    prepare_list,
)
from smartbroker_plus_sdk._resources._request import ResourceRequest


def test_build_list_request_method_and_path() -> None:
    req = build_list_request()

    assert req.method == "GET"
    assert req.path == "/trading/api/v1/exchangeMappingList"


def test_build_list_request_no_body_or_params() -> None:
    req = build_list_request()

    assert req.json_body is None
    assert req.query_params is None


def test_prepare_list_returns_request_and_model() -> None:
    req, model = prepare_list()

    assert req == ResourceRequest(
        method="GET", path="/trading/api/v1/exchangeMappingList"
    )
    assert model is ExchangeMappingList

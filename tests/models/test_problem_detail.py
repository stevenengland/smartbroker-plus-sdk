"""Tests for ProblemDetail model (RFC 9457 error responses)."""

from smartbroker_plus_api._models._common import ProblemDetail


class TestProblemDetailDeserialization:
    def test_full_vendor_error_response(self) -> None:
        raw = {
            "type": "about:blank",
            "title": "Invalid request",
            "status": 400,
            "detail": "limit must be null if model is QUOTE",
            "instance": "/v1/portfolios/portfolioId/orders/calculate/basic",
            "properties": {"messageKey": "ORDER_REJECTED"},
        }
        problem = ProblemDetail.model_validate(raw)

        assert problem.type == "about:blank"
        assert problem.title == "Invalid request"
        assert problem.status == 400
        assert problem.detail == "limit must be null if model is QUOTE"
        assert problem.instance == "/v1/portfolios/portfolioId/orders/calculate/basic"
        assert problem.properties == {"messageKey": "ORDER_REJECTED"}

    def test_minimal_payload(self) -> None:
        raw = {"status": 500}
        problem = ProblemDetail.model_validate(raw)

        assert problem.status == 500
        assert problem.type is None
        assert problem.title is None
        assert problem.detail is None
        assert problem.instance is None
        assert problem.properties is None

    def test_round_trip_serialization(self) -> None:
        raw = {
            "type": "about:blank",
            "title": "Order abgelehnt",
            "status": 400,
            "detail": "Kontostand nicht ausreichend",
            "instance": "/v1/portfolios/123/orders/create/basic",
            "properties": {"messageKey": "BUYINGPOWER_EXCEEDED"},
        }
        problem = ProblemDetail.model_validate(raw)
        serialized = problem.model_dump(exclude_none=True)

        assert serialized == raw

    def test_message_key_property_access(self) -> None:
        raw = {
            "status": 400,
            "properties": {"messageKey": "INSUFFICIENT_BALANCE"},
        }
        problem = ProblemDetail.model_validate(raw)

        assert problem.message_key == "INSUFFICIENT_BALANCE"

    def test_message_key_is_none_when_properties_absent(self) -> None:
        raw = {"status": 404}
        problem = ProblemDetail.model_validate(raw)

        assert problem.message_key is None

    def test_message_key_is_none_when_key_missing(self) -> None:
        raw = {"status": 400, "properties": {"other": "value"}}
        problem = ProblemDetail.model_validate(raw)

        assert problem.message_key is None

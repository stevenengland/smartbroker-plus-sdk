"""Path redaction for user-facing exception messages."""

import pytest

from smartbroker_plus_sdk import OrderStateScope
from smartbroker_plus_sdk._transport._path_redaction import redact_path

_PORTFOLIO_ID = "8904485001"
_POSITIONS = f"/b2b/api/v1/portfolios/{_PORTFOLIO_ID}/account/DE0001234567/positions"
_POSITIONS_REDACTED = "/b2b/api/v1/portfolios/{id}/account/{id}/positions"


class TestRedactPath:
    @pytest.mark.parametrize(
        ("path", "expected"),
        [
            pytest.param(_POSITIONS, _POSITIONS_REDACTED, id="positions"),
            pytest.param(
                "/b2b/api/v1/portfolios/PF-000123/orders/create/basic",
                "/b2b/api/v1/portfolios/{id}/orders/create/basic",
                id="order-create",
            ),
            pytest.param(
                "/b2b/api/v1/portfolios/p1/orders/byid/4711",
                "/b2b/api/v1/portfolios/{id}/orders/byid/{id}",
                id="order-by-internal-id",
            ),
            pytest.param(
                "/b2b/api/v1/portfolios/portfolio-id/account/ACC-1/positions",
                "/b2b/api/v1/portfolios/{id}/account/{id}/positions",
                id="word-shaped-identifiers",
            ),
            pytest.param(
                "/b2b/api/v2/accounttransactions",
                "/b2b/api/v2/accounttransactions",
                id="no-identifiers",
            ),
            pytest.param(
                "/b2b/api/v1/trading/exchangeMappingList",
                "/b2b/api/v1/trading/exchangeMappingList",
                id="camel-case-literal",
            ),
        ],
    )
    def test_redacts_identifier_segments(self, path: str, expected: str) -> None:
        assert redact_path(path) == expected

    def test_keeps_only_the_path_of_an_absolute_url(self) -> None:
        absolute = f"https://api.example.test{_POSITIONS}?portfolioId=8904485001"

        assert redact_path(absolute) == _POSITIONS_REDACTED

    @pytest.mark.parametrize(
        "scope", list(OrderStateScope), ids=[scope.value for scope in OrderStateScope]
    )
    def test_keeps_every_orders_list_scope(self, scope: OrderStateScope) -> None:
        """A closed enum is a literal the path builders emit, not an identifier.

        Pinned against the enum rather than a fixed list so that adding a
        scope fails here instead of silently reducing the orders-list
        endpoint to the shape of get-order-by-number.
        """
        path = f"/b2b/api/v1/portfolios/{_PORTFOLIO_ID}/orders/{scope.value}"

        expected = f"/b2b/api/v1/portfolios/{{id}}/orders/{scope.value}"
        assert redact_path(path) == expected

    def test_keeps_the_keycloak_endpoint_shape(self) -> None:
        """The realm identifies the customer; the endpoint around it does not."""
        path = "/realms/customer-realm/protocol/openid-connect/token"

        expected = "/realms/{id}/protocol/openid-connect/token"
        assert redact_path(path) == expected

    def test_redacts_an_unknown_segment(self) -> None:
        assert redact_path("/b2b/api/v1/newresource") == "/b2b/api/v1/{id}"

    def test_redacts_a_path_the_url_parser_rejects(self) -> None:
        """Redaction is total: it builds a display string, it cannot fail."""
        assert redact_path("http://[::1") == "{id}"

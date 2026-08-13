"""Network-free tests for the sandbox probe diagnostics helper.

``describe`` is a security boundary: sandbox reconnaissance probes format
failed vendor responses into assertion messages, and those responses are
RFC 9457 documents whose ``instance`` repeats the account-scoped request
path. Every probe that calls it does so only when a live sandbox request
fails, so without these tests the boundary is never exercised by the
ordinary suite — the leak would reappear silently.
"""

from __future__ import annotations

import httpx

from tests.sandbox._raw_probe import (  # private-import-allow: test-suite-internal helper
    describe,
)

_PORTFOLIO_ID = "PF-000123"  # pragma: allowlist secret
_ACCOUNT_NUMBER = "1234567890"  # pragma: allowlist secret


def _problem_response(status_code: int, **fields: object) -> httpx.Response:
    return httpx.Response(status_code=status_code, json=dict(fields))


class TestDescribeReportsTheStatus:
    def test_reports_the_status_code_for_an_empty_body(self) -> None:
        response = httpx.Response(status_code=400)

        assert describe(response) == "HTTP 400"

    def test_reports_the_status_code_for_a_non_object_body(self) -> None:
        response = httpx.Response(status_code=502, json=["boom"])

        assert describe(response) == "HTTP 502"

    def test_reports_the_status_code_for_a_malformed_body(self) -> None:
        response = httpx.Response(status_code=500, content=b"<html>nope</html>")

        assert describe(response) == "HTTP 500"


class TestDescribeKeepsIdentifiersOut:
    def test_omits_the_instance_path_that_carries_the_identifiers(self) -> None:
        response = _problem_response(
            400,
            status=400,
            title="Bad Request",
            instance=(
                f"/b2b/api/v2/portfolios/{_PORTFOLIO_ID}"
                f"/account/{_ACCOUNT_NUMBER}/transactions"
            ),
        )

        described = describe(response)

        assert _PORTFOLIO_ID not in described
        assert _ACCOUNT_NUMBER not in described
        assert "instance" not in described

    def test_omits_detail_because_the_vendor_writes_identifiers_into_it(
        self,
    ) -> None:
        response = _problem_response(
            400,
            status=400,
            title="Bad Request",
            detail=f"Konto {_ACCOUNT_NUMBER} nicht gefunden",
        )

        described = describe(response)

        assert _ACCOUNT_NUMBER not in described
        assert "detail" not in described

    def test_omits_a_title_bearing_an_identifier(self) -> None:
        """``title`` is vendor free text, not a guaranteed generic label.

        Nothing in RFC 9457 stops a vendor writing an account number into
        the title, and no observed corpus response carries a title at all,
        so treating it as intrinsically safe would rest on an assumption
        this repository has never tested.
        """
        response = _problem_response(
            403,
            status=403,
            title=f"Account {_ACCOUNT_NUMBER} unavailable",
        )

        described = describe(response)

        assert _ACCOUNT_NUMBER not in described

    def test_omits_any_field_at_all(self) -> None:
        response = _problem_response(
            403,
            status=403,
            title="Forbidden",
            type="urn:vendor:error",
            portfolioId=_PORTFOLIO_ID,
        )

        described = describe(response)

        assert described == "HTTP 403"


class TestDescribeReportsNothingButTheStatus:
    def test_drops_even_the_generic_problem_labels(self) -> None:
        response = _problem_response(400, status=400, title="Bad Request")

        assert describe(response) == "HTTP 400"

    def test_output_is_the_status_line_whatever_the_body(self) -> None:
        response = _problem_response(404, title="Not Found", detail="nope")

        assert describe(response) == "HTTP 404"

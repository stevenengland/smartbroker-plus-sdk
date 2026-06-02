"""Unit tests for the sandbox response recorder event-hook.

Covers raw-body persistence when SB_SANDBOX_CAPTURE_DIR is set and
the inert no-write path when it is unset, via an injected fake
httpx.Response and an injected env mapping.
"""

from __future__ import annotations

from pathlib import Path

import httpx

from tests.sandbox._response_recorder import (  # private-import-allow: test-suite-internal helper
    record_response,
)

_DEFAULT_URL = "https://api.sand.example.com/b2b/api/v1/portfolios/8904485001/orders/calculate/basic"


def _fake_response(
    body: bytes,
    method: str = "POST",
    url: str = _DEFAULT_URL,
) -> httpx.Response:
    request = httpx.Request(method, url)
    return httpx.Response(200, content=body, request=request)


class TestRecordResponse:
    def test_writes_raw_body_keyed_by_method_and_endpoint(self, tmp_path: Path) -> None:
        body = b'{"calculatedOrder": {"units": 1.0}}'
        env = {"SB_SANDBOX_CAPTURE_DIR": str(tmp_path)}

        written = record_response(_fake_response(body), env=env)

        expected = (
            tmp_path
            / "POST_b2b_api_v1_portfolios_8904485001_orders_calculate_basic.json"
        )
        assert written == expected
        assert expected.read_bytes() == body

    def test_no_filesystem_write_when_capture_dir_unset(self, tmp_path: Path) -> None:
        written = record_response(_fake_response(b'{"orderId": "o-1"}'), env={})

        assert written is None
        assert list(tmp_path.iterdir()) == []

    def test_records_body_that_would_fail_model_parsing(self, tmp_path: Path) -> None:
        body = b'{"unexpected": null, "calculatedOrder": {}}'
        env = {"SB_SANDBOX_CAPTURE_DIR": str(tmp_path)}

        written = record_response(
            _fake_response(body, method="GET", url="https://api.sand.example.com/x/y"),
            env=env,
        )

        assert written == tmp_path / "GET_x_y.json"
        assert written is not None
        assert written.read_bytes() == body

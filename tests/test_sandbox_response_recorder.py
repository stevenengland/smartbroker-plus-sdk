"""Unit tests for the sandbox response recorder event-hook.

Covers raw-body persistence when SB_SANDBOX_CAPTURE_DIR names an existing
directory, the inert no-write path when it is unset or names none, and the
skipped authorization-server responses, via an injected fake httpx.Response
and an injected env mapping.
"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from smartbroker_plus_sdk import AuthEndpoints, Environment, resolve_environment
from tests.sandbox._response_recorder import (
    record_response,
)

_DEFAULT_URL = "https://api.sand.example.com/b2b/api/v1/portfolios/8904485001/orders/calculate/basic"
_OIDC_URL = "https://auth.sand.example.com/realms/made-up/protocol/openid-connect"
_AUTH_BASE_OVERRIDE = "https://sso.example.com/realms/made-up"


def _sdk_endpoints() -> list[AuthEndpoints]:
    declared = [resolve_environment(env) for env in Environment]
    overridden = [
        resolve_environment(env, override_auth_base=_AUTH_BASE_OVERRIDE)
        for env in Environment
    ]
    return declared + overridden


def _sdk_authorization_server_urls() -> list[str]:
    urls: list[str] = []
    for endpoints in _sdk_endpoints():
        urls.extend((endpoints.token_url, endpoints.logout_url))
    return list(dict.fromkeys(urls))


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

    def test_records_nothing_once_the_capture_directory_is_gone(
        self, tmp_path: Path
    ) -> None:
        # given — the capture removed its raw directory, the variable still names it
        removed = tmp_path / "removed"
        removed.mkdir()
        removed.rmdir()
        env = {"SB_SANDBOX_CAPTURE_DIR": str(removed / "market-buy")}

        # when
        written = record_response(_fake_response(b'{"orderId": "o-1"}'), env=env)

        # then — no directory recreated with umask permissions, no raw body
        assert written is None
        assert list(tmp_path.iterdir()) == []

    def test_records_nothing_from_the_token_endpoint(self, tmp_path: Path) -> None:
        # given — a mid-run token refresh passes through the hooked client
        body = b'{"access_token": "made-up-access", "refresh_token": "made-up-refresh"}'
        env = {"SB_SANDBOX_CAPTURE_DIR": str(tmp_path)}

        # when
        written = record_response(
            _fake_response(body, url=f"{_OIDC_URL}/token"), env=env
        )

        # then — no live token reaches the raw directory
        assert written is None
        assert list(tmp_path.iterdir()) == []

    def test_records_nothing_from_the_logout_endpoint(self, tmp_path: Path) -> None:
        env = {"SB_SANDBOX_CAPTURE_DIR": str(tmp_path)}

        written = record_response(
            _fake_response(b"", url=f"{_OIDC_URL}/logout"), env=env
        )

        assert written is None
        assert list(tmp_path.iterdir()) == []

    def test_still_records_an_api_response_under_its_usual_name(
        self, tmp_path: Path
    ) -> None:
        body = b'{"orders": []}'
        env = {"SB_SANDBOX_CAPTURE_DIR": str(tmp_path)}
        url = (
            "https://api.sand.example.com/b2b/api/v2/portfolios/8904485001/orders/open"
        )

        written = record_response(_fake_response(body, method="GET", url=url), env=env)

        expected = tmp_path / "GET_b2b_api_v2_portfolios_8904485001_orders_open.json"
        assert written == expected
        assert expected.read_bytes() == body


class TestRecorderSkipsTheSdksOwnAuthorizationServerUrls:
    """Pins the skip to the URLs the SDK builds, not to hand-written ones.

    The capture's client builder resolves its endpoints through
    ``resolve_environment``, with the sandbox's optional authorization-server
    override. Should the SDK change how it builds a token or logout URL, the
    recorder's marker would stop matching and a refresh would write tokens to
    disk again; these cases fail first.
    """

    @pytest.mark.parametrize("url", _sdk_authorization_server_urls())
    def test_records_nothing_from_an_sdk_built_endpoint(
        self, tmp_path: Path, url: str
    ) -> None:
        env = {"SB_SANDBOX_CAPTURE_DIR": str(tmp_path)}
        body = b'{"access_token": "made-up-access"}'

        written = record_response(_fake_response(body, url=url), env=env)

        assert written is None
        assert list(tmp_path.iterdir()) == []

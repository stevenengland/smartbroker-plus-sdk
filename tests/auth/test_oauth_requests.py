"""Pure-helper tests for the OAuth2 request builders.

No httpx, no mockito — just assertions over the form body and headers
returned by each ``prepare_*`` / ``build_*_form`` function.
"""

# Exercises internal OAuth layer; retains internal imports per public-surface exception rule (see issue #45).

import dataclasses
import logging

import pytest

from smartbroker_plus_sdk._auth._oauth_requests import (
    OAuthFormRequest,
    build_exchange_form,
    build_logout_form,
    build_refresh_form,
    prepare_exchange,
    prepare_logout,
    prepare_refresh,
)
from smartbroker_plus_sdk.exceptions import AuthenticationError

_CLIENT_ID = "client-1"
_CLIENT_SECRET = "secret-1"
_CODE = "auth-code"
_REDIRECT = "https://app.example/callback"
_VERIFIER = "pkce-verifier"
_ACCESS = "access-123"
_REFRESH = "refresh-456"


class TestBuildExchangeForm:
    """build_exchange_form maps the authorization_code grant fields."""

    def test_builds_form(self) -> None:
        form = build_exchange_form(
            _CLIENT_ID, _CLIENT_SECRET, _CODE, _REDIRECT, _VERIFIER
        )
        assert form == {
            "grant_type": "authorization_code",
            "code": _CODE,
            "redirect_uri": _REDIRECT,
            "client_id": _CLIENT_ID,
            "client_secret": _CLIENT_SECRET,
            "code_verifier": _VERIFIER,
        }


class TestBuildRefreshForm:
    """build_refresh_form maps the refresh_token grant fields."""

    def test_builds_form(self) -> None:
        form = build_refresh_form(_REFRESH, _CLIENT_ID, _CLIENT_SECRET)
        assert form == {
            "grant_type": "refresh_token",
            "refresh_token": _REFRESH,
            "client_id": _CLIENT_ID,
            "client_secret": _CLIENT_SECRET,
        }


class TestBuildLogoutForm:
    """build_logout_form maps the logout revocation fields."""

    def test_builds_form(self) -> None:
        form = build_logout_form(_CLIENT_ID, _REFRESH)
        assert form == {
            "client_id": _CLIENT_ID,
            "refresh_token": _REFRESH,
        }


class TestPrepareExchange:
    """prepare_exchange yields a form-only request for the code grant."""

    def test_returns_form_without_headers(self) -> None:
        req = prepare_exchange(_CLIENT_ID, _CLIENT_SECRET, _CODE, _REDIRECT, _VERIFIER)
        assert req == OAuthFormRequest(
            form=build_exchange_form(
                _CLIENT_ID, _CLIENT_SECRET, _CODE, _REDIRECT, _VERIFIER
            ),
        )
        assert req.headers is None

    def test_frozen(self) -> None:
        req = prepare_exchange(_CLIENT_ID, _CLIENT_SECRET, _CODE, _REDIRECT, _VERIFIER)
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(req, "form", {})


class TestPrepareRefresh:
    """prepare_refresh guards the stored refresh token, then shapes the form."""

    def test_returns_form_when_token_present(self) -> None:
        req = prepare_refresh(_REFRESH, _CLIENT_ID, _CLIENT_SECRET)
        assert req == OAuthFormRequest(
            form=build_refresh_form(_REFRESH, _CLIENT_ID, _CLIENT_SECRET),
        )

    def test_raises_when_refresh_token_missing(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING):
            with pytest.raises(AuthenticationError, match="No refresh token available"):
                prepare_refresh(None, _CLIENT_ID, _CLIENT_SECRET)
        assert "Refresh attempted without refresh token" in caplog.text

    def test_raises_when_refresh_token_empty(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING):
            with pytest.raises(AuthenticationError, match="No refresh token available"):
                prepare_refresh("", _CLIENT_ID, _CLIENT_SECRET)
        assert "Refresh attempted without refresh token" in caplog.text


class TestPrepareLogout:
    """prepare_logout guards both tokens and carries the bearer header."""

    def test_returns_form_with_bearer_header(self) -> None:
        req = prepare_logout(_CLIENT_ID, _ACCESS, _REFRESH)
        assert req == OAuthFormRequest(
            form=build_logout_form(_CLIENT_ID, _REFRESH),
            headers={"Authorization": f"Bearer {_ACCESS}"},
        )

    def test_raises_when_access_token_missing(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING):
            with pytest.raises(
                AuthenticationError, match="No tokens available for logout"
            ):
                prepare_logout(_CLIENT_ID, None, _REFRESH)
        assert "Logout attempted without tokens" in caplog.text

    def test_raises_when_refresh_token_missing(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING):
            with pytest.raises(
                AuthenticationError, match="No tokens available for logout"
            ):
                prepare_logout(_CLIENT_ID, _ACCESS, None)
        assert "Logout attempted without tokens" in caplog.text

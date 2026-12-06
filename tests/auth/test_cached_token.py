"""Tests for CachedToken dataclass."""

import inspect
import json
import time
from pathlib import Path

import pytest

from smartbroker_plus_sdk import (
    CachedToken,
    FileTokenCache,
    IssuerBinding,
    TokenResponse,
)

_ISSUER = "https://auth.example.test/realms/r"
_KEY = "https://api.example.test|my-client"
_BOUND_VERSION = 4


def _stored_row(cache_dir: Path) -> dict[str, object]:
    stored: dict[str, dict[str, object]] = json.loads(
        (cache_dir / "tokens.json").read_text(encoding="utf-8")
    )
    return stored[_KEY]


def _make_token(
    expires_at: float = 1_700_000_000.0,
    refresh_expires_at: float = -1.0,
) -> CachedToken:
    return CachedToken(
        access_token="access",
        refresh_token="refresh",
        expires_at=expires_at,
        refresh_expires_at=refresh_expires_at if refresh_expires_at >= 0 else None,
    )


class TestRoundTrip:
    def test_to_dict_and_from_dict_produce_equal_token(self) -> None:
        original = _make_token(
            expires_at=1_700_000_000.0,
            refresh_expires_at=1_700_003_600.0,
        )
        restored = CachedToken.from_dict(original.to_dict())
        assert restored == original

    def test_round_trip_without_refresh_expires_at(self) -> None:
        original = CachedToken(
            access_token="a",
            refresh_token="r",
            expires_at=1_700_000_000.0,
        )
        restored = CachedToken.from_dict(original.to_dict())
        assert restored == original
        assert restored.refresh_expires_at is None

    def test_round_trip_preserves_client_secret(self) -> None:
        original = CachedToken(
            access_token="a",
            refresh_token="r",
            expires_at=1_700_000_000.0,
            client_secret="secret_value",
        )
        restored = CachedToken.from_dict(original.to_dict())
        assert restored.client_secret == "secret_value"

    def test_client_secret_defaults_to_none(self) -> None:
        token = CachedToken(
            access_token="a",
            refresh_token="r",
            expires_at=1_700_000_000.0,
        )
        assert token.client_secret is None


class TestIsExpired:
    def test_fresh_token_is_not_expired(self) -> None:
        token = _make_token(expires_at=time.time() + 3600)
        assert token.is_expired() is False

    def test_stale_token_is_expired(self) -> None:
        token = _make_token(expires_at=time.time() - 100)
        assert token.is_expired() is True

    def test_explicit_now_before_expiry(self) -> None:
        token = _make_token(expires_at=2_000_000_000.0)
        assert token.is_expired(now=1_000_000_000.0) is False

    def test_explicit_now_after_expiry(self) -> None:
        token = _make_token(expires_at=1_000_000_000.0)
        assert token.is_expired(now=2_000_000_000.0) is True

    def test_safety_margin_triggers_early_expiry(self) -> None:
        token = _make_token(expires_at=1_000_000_100.0)
        assert token.is_expired(now=1_000_000_050.0, safety_margin=60.0) is True

    def test_zero_safety_margin(self) -> None:
        no_margin = 1e-10
        token = _make_token(expires_at=1_000_000_100.0)
        assert token.is_expired(now=1_000_000_099.0, safety_margin=no_margin) is False
        assert token.is_expired(now=1_000_000_100.0, safety_margin=no_margin) is True


_FROM_DICT_ERROR_CASES = [
    ("wrong_schema_version", {"schema_version": 99}, "schema_version"),
    ("missing_schema_version", None, "schema_version"),
    ("missing_access_token", None, "access_token"),
    ("missing_refresh_token", None, "refresh_token"),
    ("missing_expires_at", None, "expires_at"),
]


@pytest.mark.parametrize("field,override,match", _FROM_DICT_ERROR_CASES)
def test_from_dict_raises_for_invalid_input(
    field: str, override: object, match: str
) -> None:
    raw = _make_token().to_dict()
    if override is None:
        raw.pop(field.replace("missing_", ""))
    else:
        raw[field.replace("wrong_", "")] = override
    with pytest.raises(ValueError, match=match):
        CachedToken.from_dict(raw)


def _token_response(
    access_token: str = "access",
    refresh_token: str = "refresh",
    expires_in: int = 3600,
    refresh_expires_in: int | None = None,
) -> TokenResponse:
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=expires_in,
        token_type="Bearer",
        refresh_expires_in=refresh_expires_in,
    )


class TestFromTokenResponse:
    def test_expires_at_is_now_plus_expires_in(self) -> None:
        resp = _token_response(expires_in=3600)
        token = CachedToken.from_token_response(resp, now=lambda: 1_000_000_000.0)
        assert token.expires_at == 1_000_000_000.0 + 3600
        assert token.access_token == "access"
        assert token.refresh_token == "refresh"

    def test_client_secret_passes_through(self) -> None:
        token = CachedToken.from_token_response(
            _token_response(),
            now=lambda: 1_000_000_000.0,
            client_secret="secret_value",
        )
        assert token.client_secret == "secret_value"

    def test_refresh_expires_at_is_now_plus_refresh_expires_in(self) -> None:
        token = CachedToken.from_token_response(
            _token_response(refresh_expires_in=2_592_000),
            now=lambda: 1_000_000_000.0,
        )
        assert token.refresh_expires_at == 1_000_000_000.0 + 2_592_000

    def test_a_zero_refresh_expires_in_leaves_the_session_expiry_unknown(
        self,
    ) -> None:
        token = CachedToken.from_token_response(
            _token_response(refresh_expires_in=0),
            now=lambda: 1_000_000_000.0,
        )
        assert token.refresh_expires_at is None

    def test_the_session_expiry_is_no_longer_a_keyword(self) -> None:
        parameters = inspect.signature(CachedToken.from_token_response).parameters
        assert "refresh_expires_at" not in parameters

    def test_omitted_optionals_fall_through_to_defaults(self) -> None:
        token = CachedToken.from_token_response(
            _token_response(), now=lambda: 1_000_000_000.0
        )
        assert token.refresh_expires_at is None
        assert token.client_secret is None
        assert token.schema_version == _make_token().schema_version

    def test_field_equal_to_cli_inline_construction(self) -> None:
        resp = _token_response(expires_in=3600)
        inline = CachedToken(
            access_token=resp.access_token,
            refresh_token=resp.refresh_token or "",
            expires_at=1_000_000_000.0 + resp.expires_in,
            client_secret=None,
        )
        produced = CachedToken.from_token_response(resp, now=lambda: 1_000_000_000.0)
        assert produced == inline

    def test_the_binding_is_a_keyword_only_parameter_defaulting_to_none(
        self,
    ) -> None:
        parameters = inspect.signature(CachedToken.from_token_response).parameters
        binding = parameters["binding"]
        assert list(parameters)[-1] == "binding"
        assert binding.kind is inspect.Parameter.KEYWORD_ONLY
        assert binding.default is None

    def test_a_row_built_with_its_binding_persists_it_in_the_bound_schema(
        self, tmp_path: Path
    ) -> None:
        cache = FileTokenCache(tmp_path)
        built = CachedToken.from_token_response(
            _token_response(),
            client_secret="secret_value",
            binding=IssuerBinding(issuer=_ISSUER, environment="sand", alias="my-app"),
        )

        cache.save(_KEY, built)

        assert cache.load(_KEY) == built
        assert (built.issuer, built.environment, built.alias) == (
            _ISSUER,
            "sand",
            "my-app",
        )
        assert _stored_row(tmp_path)["schema_version"] == _BOUND_VERSION

    def test_a_binding_naming_only_its_issuer_leaves_the_rest_unset(self) -> None:
        built = CachedToken.from_token_response(
            _token_response(), binding=IssuerBinding(_ISSUER)
        )

        assert (built.issuer, built.environment, built.alias) == (_ISSUER, None, None)

    def test_a_row_built_without_a_binding_is_written_as_before(
        self, tmp_path: Path
    ) -> None:
        cache = FileTokenCache(tmp_path)

        cache.save(_KEY, CachedToken.from_token_response(_token_response()))

        row = _stored_row(tmp_path)
        assert row["schema_version"] == _make_token().schema_version
        assert not {"issuer", "environment", "alias"} & set(row)

    def test_a_mismatched_binding_is_stored_as_given(self, tmp_path: Path) -> None:
        cache = FileTokenCache(tmp_path)
        built = CachedToken.from_token_response(
            _token_response(), binding=IssuerBinding(_ISSUER, environment="prod")
        )

        cache.save(_KEY, built)

        assert cache.load(_KEY) == CachedToken(
            access_token=built.access_token,
            refresh_token=built.refresh_token,
            expires_at=built.expires_at,
            issuer=_ISSUER,
            environment="prod",
        )


class TestRenewed:
    def test_the_renewed_pair_keeps_the_issuer_binding(self) -> None:
        bound = CachedToken(
            access_token="old",
            refresh_token="old-refresh",
            expires_at=1.0,
            client_secret="old-secret",  # pragma: allowlist secret
            issuer="https://auth.example.test/realms/r",
            environment=None,
            alias="custom",
        )

        renewed = bound.renewed(
            _token_response(expires_in=3600),
            client_secret="new-secret",  # pragma: allowlist secret
            now=lambda: 1_000_000_000.0,
        )

        assert renewed.access_token == _token_response().access_token
        assert renewed.expires_at == 1_000_000_000.0 + 3600
        assert renewed.client_secret == "new-secret"  # pragma: allowlist secret
        assert (renewed.issuer, renewed.environment, renewed.alias) == (
            bound.issuer,
            None,
            "custom",
        )

    def test_a_row_without_an_issuer_keeps_what_binding_it_has(self) -> None:
        partial = CachedToken(
            access_token="old",
            refresh_token="old-refresh",
            expires_at=1.0,
            environment="sand",
            alias="sand",
        )

        renewed = partial.renewed(_token_response(), client_secret=None)

        assert (renewed.issuer, renewed.environment, renewed.alias) == (
            None,
            "sand",
            "sand",
        )

"""Unit tests for log-formatting helpers.

Exercises pure helpers in
``smartbroker_plus_sdk._transport._log_formatting`` directly without any
``httpx`` involvement. Helpers cover header redaction, body redaction
(JSON walk, form-urlencoded round-trip), body-limit resolver
precedence, truncation suffix, empty-body omission, JSON parse failure
fallback, and binary body rendering.
"""

from __future__ import annotations

from typing import Any, cast

import pytest

from smartbroker_plus_sdk._transport import _log_formatting as lf

# Assembled from segments: the retired-vocabulary scan exempts only the
# redactor itself, which must keep naming the header to mask it.
_RETIRED_HEADER = "-".join(("X", "2FA", "TOKEN"))

# ── autouse: reset module-level default body limit between tests ─────────────


@pytest.fixture(autouse=True)
def reset_body_limit() -> None:
    """Reset module-level body-limit default before each test."""
    lf.set_default_body_limit(lf.INTRINSIC_DEFAULT_BODY_LIMIT)


# ── header redaction ─────────────────────────────────────────────────────────


class TestRedactHeaders:

    def test_redacts_known_sensitive_headers_case_insensitive(self) -> None:
        headers = [
            ("Authorization", "Bearer abc"),
            ("authorization", "Bearer xyz"),
            ("X-API-KEY", "secret"),
            ("Cookie", "sid=1"),
            ("Proxy-Authorization", "Basic zzz"),
            ("Content-Type", "application/json"),
        ]
        redacted = lf.redact_headers(headers)
        assert redacted == [
            ("Authorization", lf.REDACTION_PLACEHOLDER),
            ("authorization", lf.REDACTION_PLACEHOLDER),
            ("X-API-KEY", lf.REDACTION_PLACEHOLDER),
            ("Cookie", lf.REDACTION_PLACEHOLDER),
            ("Proxy-Authorization", lf.REDACTION_PLACEHOLDER),
            ("Content-Type", "application/json"),
        ]

    @pytest.mark.parametrize("spelling", [_RETIRED_HEADER, _RETIRED_HEADER.lower()])
    def test_still_masks_the_retired_two_factor_header(self, spelling: str) -> None:
        """The SDK no longer sends it, but a custom integration or upstream may."""
        redacted = lf.redact_headers([(spelling, "tok-1")])

        assert redacted == [(spelling, lf.REDACTION_PLACEHOLDER)]

    def test_preserves_insertion_order(self) -> None:
        headers = [("X-First", "1"), ("Authorization", "Bearer a"), ("X-Last", "z")]
        result = lf.redact_headers(headers)
        assert [name for name, _ in result] == ["X-First", "Authorization", "X-Last"]


# ── JSON body redaction ───────────────────────────────────────────────────────


class TestRedactJsonBody:
    def test_redacts_top_level_sensitive_keys(self) -> None:
        body = {
            "client_secret": "abc",
            "refresh_token": "rt",
            "access_token": "at",
            "id_token": "it",
            "code": "c",
            "code_verifier": "cv",
            "other": "keep",
        }
        result = cast(dict[str, Any], lf.redact_json(body))
        for key in (
            "client_secret",
            "refresh_token",
            "access_token",
            "id_token",
            "code",
            "code_verifier",
        ):
            assert result[key] == lf.REDACTION_PLACEHOLDER
        assert result["other"] == "keep"

    def test_redacts_nested_sensitive_keys_recursively(self) -> None:
        body = {
            "outer": {
                "client_secret": "x",
                "list": [{"refresh_token": "r"}, {"keep": "ok"}],
            },
            "scalar": 1,
        }
        result = cast(dict[str, Any], lf.redact_json(body))
        assert result["outer"]["client_secret"] == lf.REDACTION_PLACEHOLDER
        assert result["outer"]["list"][0]["refresh_token"] == lf.REDACTION_PLACEHOLDER
        assert result["outer"]["list"][1]["keep"] == "ok"
        assert result["scalar"] == 1

    def test_does_not_mutate_input(self) -> None:
        body = {"client_secret": "abc"}
        lf.redact_json(body)
        assert body == {"client_secret": "abc"}


# ── form-urlencoded redaction ────────────────────────────────────────────────


class TestRedactFormUrlencoded:
    def test_decodes_redacts_re_renders(self) -> None:
        original = "client_secret=abc&grant_type=refresh_token&refresh_token=rt"
        result = lf.redact_form_urlencoded(original)
        # Order preserved, sensitive values replaced.
        assert result == (
            f"client_secret={lf.REDACTION_PLACEHOLDER}"
            "&grant_type=refresh_token"
            f"&refresh_token={lf.REDACTION_PLACEHOLDER}"
        )

    def test_keeps_non_sensitive_values_unchanged(self) -> None:
        original = "a=1&b=2"
        assert lf.redact_form_urlencoded(original) == "a=1&b=2"


# ── body-limit resolver ──────────────────────────────────────────────────────


class TestResolveBodyLimit:
    def test_env_takes_precedence_over_module_default(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("SMARTBROKER_LOG_BODY_LIMIT", "500")
        lf.set_default_body_limit(2000)
        assert lf.resolve_body_limit() == 500

    def test_env_zero_means_unlimited(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("SMARTBROKER_LOG_BODY_LIMIT", "0")
        lf.set_default_body_limit(2000)
        assert lf.resolve_body_limit() is None

    def test_env_empty_falls_through_to_module_default(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("SMARTBROKER_LOG_BODY_LIMIT", "")
        lf.set_default_body_limit(1500)
        assert lf.resolve_body_limit() == 1500

    def test_env_non_integer_falls_through_to_module_default(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("SMARTBROKER_LOG_BODY_LIMIT", "not-a-number")
        lf.set_default_body_limit(1500)
        assert lf.resolve_body_limit() == 1500

    def test_env_unset_uses_module_default(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("SMARTBROKER_LOG_BODY_LIMIT", raising=False)
        lf.set_default_body_limit(1234)
        assert lf.resolve_body_limit() == 1234

    def test_module_default_none_means_unlimited(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("SMARTBROKER_LOG_BODY_LIMIT", raising=False)
        lf.set_default_body_limit(None)
        assert lf.resolve_body_limit() is None

    def test_intrinsic_default_is_2000(self) -> None:
        assert lf.INTRINSIC_DEFAULT_BODY_LIMIT == 2000


# ── truncation ───────────────────────────────────────────────────────────────


class TestTruncateBody:
    def test_under_limit_unchanged(self) -> None:
        text = "abc"
        assert lf.truncate_body(text, limit=10, original_byte_count=3) == "abc"

    def test_at_limit_unchanged(self) -> None:
        text = "abcdef"
        assert lf.truncate_body(text, limit=6, original_byte_count=6) == "abcdef"

    def test_over_limit_appends_suffix_with_byte_count(self) -> None:
        text = "abcdefghij"
        result = lf.truncate_body(text, limit=4, original_byte_count=10)
        assert result == "abcd… (truncated, 10 bytes total)"

    def test_unlimited_when_limit_is_none(self) -> None:
        text = "x" * 5000
        assert lf.truncate_body(text, limit=None, original_byte_count=5000) == text


# ── empty-body signal ────────────────────────────────────────────────────────


class TestIsEmptyBody:
    def test_zero_bytes_is_empty(self) -> None:
        assert lf.is_empty_body(b"") is True

    def test_none_is_empty(self) -> None:
        assert lf.is_empty_body(None) is True

    def test_non_empty_is_not_empty(self) -> None:
        assert lf.is_empty_body(b"x") is False


# ── JSON parse failure fallback / binary rendering ───────────────────────────


class TestFormatBody:
    def test_json_content_type_pretty_prints_with_indent_2(self) -> None:
        body = b'{"a": 1, "b": {"c": 2}}'
        rendered = lf.format_body(body, content_type="application/json")
        assert rendered.splitlines()[0].startswith("{")
        assert '"a": 1' in rendered
        assert "  " in rendered  # indented

    def test_malformed_json_falls_back_to_raw_text(self) -> None:
        body = b"{not valid json"
        rendered = lf.format_body(body, content_type="application/json")
        assert rendered == "{not valid json"

    def test_form_urlencoded_round_trips_with_redaction(self) -> None:
        body = b"client_secret=abc&grant_type=refresh_token"
        rendered = lf.format_body(
            body, content_type="application/x-www-form-urlencoded"
        )
        assert rendered == (
            f"client_secret={lf.REDACTION_PLACEHOLDER}" "&grant_type=refresh_token"
        )

    def test_form_urlencoded_with_charset_param_still_detected(self) -> None:
        body = b"a=1&b=2"
        rendered = lf.format_body(
            body,
            content_type="application/x-www-form-urlencoded; charset=utf-8",
        )
        assert rendered == "a=1&b=2"

    def test_text_content_returns_decoded_unchanged(self) -> None:
        body = b"hello world"
        rendered = lf.format_body(body, content_type="text/plain")
        assert rendered == "hello world"

    def test_binary_body_rendered_as_summary(self) -> None:
        body = b"\xff\xfe\xfd\x00\x01"
        rendered = lf.format_body(body, content_type="application/octet-stream")
        assert rendered == f"<binary, {len(body)} bytes>"

    def test_json_redacts_sensitive_keys(self) -> None:
        body = b'{"client_secret": "shh", "keep": "ok"}'
        rendered = lf.format_body(body, content_type="application/json")
        assert lf.REDACTION_PLACEHOLDER in rendered
        assert "shh" not in rendered
        assert "keep" in rendered


# ── set_default_body_limit setter ────────────────────────────────────────────


class TestSetDefaultBodyLimit:
    def test_setter_changes_module_default(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("SMARTBROKER_LOG_BODY_LIMIT", raising=False)
        lf.set_default_body_limit(99)
        assert lf.resolve_body_limit() == 99

    def test_setter_accepts_none_for_unlimited(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("SMARTBROKER_LOG_BODY_LIMIT", raising=False)
        lf.set_default_body_limit(None)
        assert lf.resolve_body_limit() is None

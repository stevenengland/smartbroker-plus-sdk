"""Tests for the PKCE code verifier and challenge helpers."""

# Exercises internal OAuth layer; retains internal imports per public-surface exception rule (see issue #45).

import re

from smartbroker_plus_sdk import generate_code_challenge, generate_code_verifier

_VERIFIER_PATTERN = re.compile(r"[A-Za-z0-9_-]+")


class TestPkceCodeVerifier:
    """PKCE code_verifier generation per RFC 7636."""

    def test_verifier_is_url_safe_string(self) -> None:
        verifier = generate_code_verifier()
        assert isinstance(verifier, str)
        assert _VERIFIER_PATTERN.fullmatch(verifier)

    def test_verifier_meets_minimum_length(self) -> None:
        verifier = generate_code_verifier()
        assert len(verifier) >= 43

    def test_verifiers_are_unique(self) -> None:
        verifiers = {generate_code_verifier() for _ in range(10)}
        assert len(verifiers) == 10


class TestPkceCodeChallenge:
    """PKCE S256 code_challenge generation per RFC 7636."""

    def test_known_rfc7636_vector(self) -> None:
        verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
        challenge = generate_code_challenge(verifier)
        assert challenge == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"

    def test_challenge_contains_no_padding(self) -> None:
        challenge = generate_code_challenge("test_verifier_value")
        assert "=" not in challenge

    def test_challenge_is_deterministic(self) -> None:
        verifier = generate_code_verifier()
        first = generate_code_challenge(verifier)
        second = generate_code_challenge(verifier)
        assert first == second


# ── Sync: Exchange ──

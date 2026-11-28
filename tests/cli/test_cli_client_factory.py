"""How a command's client is built: issuer, secret, timeout, token persistence.

Each test drives a real command and reads back what reached the network and
what the token cache holds afterwards.
"""

from __future__ import annotations

import json
from typing import Optional

import httpx
import pytest

from smartbroker_plus_sdk import CachedToken
from tests._fake_broker import (
    B2B,
    FakeBroker,
)
from tests._seeding import (
    SeededCredential,
    Seeder,
)
from tests._token_state import (
    EXPIRED,
)
from tests.cli._harness import (
    Sbplus,
)

_BASE = "http://api.example.com"
_PORTFOLIOS_PATH = f"{B2B}/portfolios"
_LIST = ("portfolios", "list")
_SAND_TOKEN_URL = (
    "https://auth.sand.paas.winning.wocio.de/realms/smartbroker"
    "/protocol/openid-connect/token"
)
_PROD_TOKEN_URL = (
    "https://secure.smartbrokerplus.de/realms/smartbroker"
    "/protocol/openid-connect/token"
)
_CUSTOM_AUTH_BASE = "https://sso.example.com/realms/myapp"
_CACHED_SECRET = "cached-secret"  # pragma: allowlist secret
_SUPPLIED_SECRET = "from-env"  # pragma: allowlist secret
_TOKENS_FILE = "tokens.json"
_SCHEMA_VERSION = 3
_DEFAULT_TIMEOUT = 30


def _stored(seed: Seeder, credential: SeededCredential) -> CachedToken:
    stored = seed.token(credential)
    assert stored is not None
    return stored


def _token_urls(broker: FakeBroker) -> list[str]:
    return [str(request.url) for request in broker.oauth.token_requests]


def _read_timeout(request: httpx.Request) -> Optional[float]:
    timeout: dict[str, Optional[float]] = request.extensions["timeout"]
    return timeout["read"]


class TestTimeout:
    @pytest.mark.parametrize(
        ("options", "expected"),
        [((), _DEFAULT_TIMEOUT), (("--timeout", "60"), 60)],
        ids=["default", "custom"],
    )
    def test_a_data_command_waits_as_long_as_it_was_told(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        options: tuple[str, ...],
        expected: float,
    ) -> None:
        seed.credential()
        listed = broker.on("GET", _PORTFOLIOS_PATH, json=[])

        assert sbplus(*options, *_LIST).exit_code == 0

        assert _read_timeout(listed.requests[0]) == expected

    @pytest.mark.parametrize(
        ("options", "expected"),
        [((), _DEFAULT_TIMEOUT), (("--timeout", "60"), 60)],
        ids=["default", "custom"],
    )
    def test_auth_refresh_waits_as_long_as_it_was_told(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        options: tuple[str, ...],
        expected: float,
    ) -> None:
        seed.credential(token=EXPIRED)

        assert sbplus(*options, "auth", "refresh").exit_code == 0

        assert _token_urls(broker) == [_SAND_TOKEN_URL]
        assert _read_timeout(broker.oauth.token_requests[0]) == expected


class TestIssuerResolution:
    """Which authorization server an expired bearer is refreshed at."""

    def test_the_stored_environment_is_used_without_globals(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.credential("sand", base_url=_BASE, token=EXPIRED)
        broker.on("GET", _PORTFOLIOS_PATH, json=[])

        assert sbplus(*_LIST).exit_code == 0

        assert _token_urls(broker) == [_SAND_TOKEN_URL]

    def test_a_stored_custom_server_is_used_without_globals(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.custom_server(_CUSTOM_AUTH_BASE, base_url=_BASE, token=EXPIRED)
        broker.on("GET", _PORTFOLIOS_PATH, json=[])

        assert sbplus(*_LIST).exit_code == 0

        assert [url.startswith(_CUSTOM_AUTH_BASE) for url in _token_urls(broker)] == [
            True
        ]

    def test_an_explicit_env_overrides_the_stored_one(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.credential("sand", base_url=_BASE, token=EXPIRED)
        broker.on("GET", _PORTFOLIOS_PATH, json=[])

        assert sbplus("--env", "prod", *_LIST).exit_code == 0

        assert _token_urls(broker) == [_PROD_TOKEN_URL]

    def test_an_explicit_auth_base_url_selects_a_custom_server(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.credential("sand", base_url=_BASE, token=EXPIRED)
        broker.on("GET", _PORTFOLIOS_PATH, json=[])

        result = sbplus("--auth-base-url", _CUSTOM_AUTH_BASE, *_LIST)

        assert result.exit_code == 0, result.output
        assert [url.startswith(_CUSTOM_AUTH_BASE) for url in _token_urls(broker)] == [
            True
        ]

    def test_no_environment_anywhere_is_a_configuration_error(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.without_prefs(_BASE, token=EXPIRED)

        result = sbplus(*_LIST)

        assert result.exit_code == 2
        assert "No environment configured. Run 'sbplus auth login' first." in (
            result.flat_stderr
        )
        assert broker.requests == []


class TestClientSecret:
    def test_the_cached_secret_is_used_when_none_is_supplied(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.credential(token=EXPIRED, client_secret=_CACHED_SECRET)
        broker.on("GET", _PORTFOLIOS_PATH, json=[])

        assert sbplus(*_LIST).exit_code == 0

        assert [form["client_secret"] for form in broker.oauth.forms()] == [
            _CACHED_SECRET
        ]

    @pytest.mark.parametrize(
        ("options", "env"),
        [
            (("--client-secret", _SUPPLIED_SECRET), {}),
            ((), {"SMARTBROKER_CLIENT_SECRET": _SUPPLIED_SECRET}),
        ],
        ids=["flag", "environment"],
    )
    def test_a_supplied_secret_overrides_the_cached_one(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        options: tuple[str, ...],
        env: dict[str, str],
    ) -> None:
        credential = seed.credential(token=EXPIRED, client_secret=_CACHED_SECRET)
        broker.on("GET", _PORTFOLIOS_PATH, json=[])

        assert sbplus(*options, *_LIST, env=env).exit_code == 0

        assert [form["client_secret"] for form in broker.oauth.forms()] == [
            _SUPPLIED_SECRET
        ]
        assert _stored(seed, credential).client_secret == _SUPPLIED_SECRET

    def test_no_secret_anywhere_is_not_persisted_as_an_empty_one(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = seed.credential(client_secret=None)
        broker.on("GET", _PORTFOLIOS_PATH, json=[])

        assert sbplus(*_LIST).exit_code == 0

        assert _stored(seed, credential).client_secret is None


class TestTokenPersistence:
    def test_a_stale_two_factor_record_is_dropped_on_persist(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = seed.credential(token=EXPIRED)
        tokens_file = seed.cache_dir / _TOKENS_FILE
        rows = json.loads(tokens_file.read_text(encoding="utf-8"))
        rows[credential.key]["two_factor"] = {
            "id": "tok-id",
            "status": "APPROVED",
            "iat": 1,
            "exp": 2,
        }
        tokens_file.write_text(json.dumps(rows), encoding="utf-8")
        broker.on("GET", _PORTFOLIOS_PATH, json=[])

        assert sbplus(*_LIST).exit_code == 0

        on_disk = json.loads(tokens_file.read_text(encoding="utf-8"))[credential.key]
        assert on_disk["access_token"] == broker.oauth.latest.access_token
        assert on_disk["schema_version"] == _SCHEMA_VERSION
        assert "two_factor" not in on_disk

    def test_a_mid_command_refresh_reaches_the_cache_before_the_command_ends(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = seed.credential(token=EXPIRED)
        seen_in_cache: list[str] = []

        def _answer(request: httpx.Request) -> httpx.Response:
            seen_in_cache.append(_stored(seed, credential).access_token)
            return httpx.Response(200, json=[])

        broker.on("GET", _PORTFOLIOS_PATH, answer=_answer)

        assert sbplus(*_LIST).exit_code == 0

        assert seen_in_cache == [broker.oauth.latest.access_token]

    def test_the_next_command_presents_the_rotated_refresh_token(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.credential(token=EXPIRED)
        broker.oauth.expires_in = 0
        broker.on("GET", _PORTFOLIOS_PATH, json=[])

        assert sbplus(*_LIST).exit_code == 0
        assert sbplus(*_LIST).exit_code == 0

        presented = [form["refresh_token"] for form in broker.oauth.forms()]
        assert presented[1] == broker.oauth.issued[0].refresh_token

    def test_a_session_left_by_an_earlier_command_is_not_persisted_by_the_next(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.credential(token=EXPIRED)
        broker.on("GET", _PORTFOLIOS_PATH, json=[])
        assert sbplus(*_LIST).exit_code == 0

        result = sbplus("auth", "logout")

        assert result.exit_code == 0, result.output
        assert seed.cached_keys() == []

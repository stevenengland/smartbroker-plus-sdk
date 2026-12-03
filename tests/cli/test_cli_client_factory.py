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
    CliResult,
    Sbplus,
)
from tests.cli._selector_conflict import (
    cache_files,
)

_BASE = "http://api.example.com"
_PORTFOLIOS_PATH = f"{B2B}/portfolios"
_LIST = ("portfolios", "list")
_TOKEN_PATH = "/protocol/openid-connect/token"
_SAND_AUTH_BASE = "https://auth.sand.paas.winning.wocio.de/realms/smartbroker"
_PROD_AUTH_BASE = "https://secure.smartbrokerplus.de/realms/smartbroker"
_SAND_TOKEN_URL = f"{_SAND_AUTH_BASE}{_TOKEN_PATH}"
_CUSTOM_AUTH_BASE = "https://sso.example.com/realms/myapp"
_URL_USER = "made-up-user"
_URL_PASSWORD = "made-up-password"  # pragma: allowlist secret
_USERINFO = f"{_URL_USER}:{_URL_PASSWORD}@"
_NO_STORED_SERVER = (
    "Configuration Error: No authorization server is stored for this credential."
    f" Neither the cached login of api.example.com (test-client @ {_BASE}) nor"
    " its preferences name one, so its tokens and client secret are not used."
    " Log in to it again with"
    f" 'sbplus --base-url {_BASE} --client-id test-client auth login'."
)
_CACHED_SECRET = "cached-secret"  # pragma: allowlist secret
_SUPPLIED_SECRET = "from-env"  # pragma: allowlist secret
_NON_ASCII_SECRET = "gehëim"  # pragma: allowlist secret
_UNDECODABLE_PREFIX = "made-up-undecodable"
_UNDECODABLE_SECRET = f"{_UNDECODABLE_PREFIX}-\udcff"
_SUPPLIED = [
    (("--client-secret", _SUPPLIED_SECRET), {}),
    ((), {"SMARTBROKER_CLIENT_SECRET": _SUPPLIED_SECRET}),
]
_NOT_BOUND = "is not the one bound to"
_NONE_CACHED = "No client secret is cached for"
_PROD_API = "https://api.smartbrokerplus.de"
_OTHER_CLIENT = "other-client"
_TOKENS_FILE = "tokens.json"
_SCHEMA_VERSION = 4
_DEFAULT_TIMEOUT = 30


def _stored(seed: Seeder, credential: SeededCredential) -> CachedToken:
    stored = seed.token(credential)
    assert stored is not None
    return stored


def _assert_refused(
    result: CliResult,
    broker: FakeBroker,
    credential: SeededCredential,
    alias: str,
) -> None:
    stderr = result.flat_stderr
    assert result.exit_code == 2, result.output
    assert broker.requests == []
    assert "Configuration Error:" in stderr
    assert f"{alias} ({credential.client_id} @ {credential.base_url})" in stderr
    assert f"sbplus auth refresh {alias} --rotate-client-secret" in stderr
    for secret in (_SUPPLIED_SECRET, _CACHED_SECRET, _NON_ASCII_SECRET):
        assert secret not in result.output
        assert secret not in result.stderr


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

    @pytest.mark.parametrize(
        ("options", "env", "named"),
        [
            (("--env", "prod"), {}, _PROD_AUTH_BASE),
            ((), {"SMARTBROKER_ENV": "prod"}, _PROD_AUTH_BASE),
            (("--auth-base-url", _CUSTOM_AUTH_BASE), {}, _CUSTOM_AUTH_BASE),
            ((), {"SMARTBROKER_AUTH_BASE_URL": _CUSTOM_AUTH_BASE}, _CUSTOM_AUTH_BASE),
            (
                ("--env", "sand", "--auth-base-url", _CUSTOM_AUTH_BASE),
                {},
                _CUSTOM_AUTH_BASE,
            ),
        ],
        ids=[
            "env-flag",
            "env-variable",
            "auth-base-url-flag",
            "auth-base-url-variable",
            "env-with-auth-base-url",
        ],
    )
    def test_a_selector_naming_another_server_is_refused_before_any_request(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        options: tuple[str, ...],
        env: dict[str, str],
        named: str,
    ) -> None:
        seed.credential("sand", base_url=_BASE, token=EXPIRED)

        result = sbplus(*options, *_LIST, env=env)

        assert result.exit_code == 2
        assert (
            f"Configuration Error: sand (test-client @ {_BASE}) was issued by"
            f" {_SAND_AUTH_BASE}, but --env / --auth-base-url (or SMARTBROKER_ENV"
            f" / SMARTBROKER_AUTH_BASE_URL) name {named}. This command would still"
            " run as that credential: unset the selector, or switch credentials"
            " with 'sbplus auth use <alias>'."
        ) in result.flat_stderr
        assert broker.requests == []

    @pytest.mark.parametrize(
        ("options", "env"),
        [(("--env", "sand"), {}), ((), {"SMARTBROKER_ENV": "sand"})],
        ids=["flag", "variable"],
    )
    def test_an_env_naming_the_stored_environment_is_accepted(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        options: tuple[str, ...],
        env: dict[str, str],
    ) -> None:
        seed.credential("sand", base_url=_BASE, token=EXPIRED)
        broker.on("GET", _PORTFOLIOS_PATH, json=[])

        result = sbplus(*options, *_LIST, env=env)

        assert result.exit_code == 0, result.output
        assert _token_urls(broker) == [_SAND_TOKEN_URL]

    @pytest.mark.parametrize(
        ("stored", "options", "env"),
        [
            (_CUSTOM_AUTH_BASE, ("--auth-base-url", _CUSTOM_AUTH_BASE), {}),
            (
                _CUSTOM_AUTH_BASE,
                (),
                {
                    "SMARTBROKER_ENV": "sand",
                    "SMARTBROKER_AUTH_BASE_URL": _CUSTOM_AUTH_BASE,
                },
            ),
            (_SAND_AUTH_BASE, ("--env", "sand"), {}),
        ],
        ids=["auth-base-url", "env-with-auth-base-url", "env-naming-the-same-realm"],
    )
    def test_a_selector_naming_the_stored_custom_server_is_accepted(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        stored: str,
        options: tuple[str, ...],
        env: dict[str, str],
    ) -> None:
        seed.custom_server(stored, base_url=_BASE, token=EXPIRED)
        broker.on("GET", _PORTFOLIOS_PATH, json=[])

        result = sbplus(*options, *_LIST, env=env)

        assert result.exit_code == 0, result.output
        assert _token_urls(broker) == [f"{stored}{_TOKEN_PATH}"]

    def test_auth_base_url_names_the_server_when_env_is_given_too(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.credential("sand", base_url=_BASE, token=EXPIRED)
        broker.on("GET", _PORTFOLIOS_PATH, json=[])

        result = sbplus("--env", "prod", "--auth-base-url", _SAND_AUTH_BASE, *_LIST)

        assert result.exit_code == 0, result.output
        assert _token_urls(broker) == [_SAND_TOKEN_URL]

    @pytest.mark.parametrize(
        ("stored", "base_url", "selected", "shown"),
        [
            (
                _SAND_AUTH_BASE,
                _BASE,
                _CUSTOM_AUTH_BASE.replace("https://", f"https://{_USERINFO}"),
                _CUSTOM_AUTH_BASE,
            ),
            (
                _CUSTOM_AUTH_BASE.replace("https://", f"https://{_USERINFO}"),
                _BASE.replace("http://", f"http://{_USERINFO}"),
                _SAND_AUTH_BASE,
                _CUSTOM_AUTH_BASE,
            ),
        ],
        ids=["selector", "stored"],
    )
    def test_a_refusal_never_shows_credentials_embedded_in_a_url(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        stored: str,
        base_url: str,
        selected: str,
        shown: str,
    ) -> None:
        seed.custom_server(stored, base_url=base_url, token=EXPIRED)

        result = sbplus("--auth-base-url", selected, *_LIST)

        assert result.exit_code == 2
        assert shown in result.flat_stderr
        assert _URL_USER not in result.stderr
        assert _URL_PASSWORD not in result.stderr
        assert broker.requests == []

    def test_no_stored_server_is_a_configuration_error(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.without_prefs(_BASE, token=EXPIRED)

        result = sbplus(*_LIST)

        assert result.exit_code == 2
        assert _NO_STORED_SERVER in result.flat_stderr
        assert broker.requests == []

    @pytest.mark.parametrize(
        ("options", "env"),
        [
            (("--env", "sand"), {}),
            ((), {"SMARTBROKER_ENV": "sand"}),
            (("--auth-base-url", _CUSTOM_AUTH_BASE), {}),
            ((), {"SMARTBROKER_AUTH_BASE_URL": _CUSTOM_AUTH_BASE}),
        ],
        ids=[
            "env-flag",
            "env-variable",
            "auth-base-url-flag",
            "auth-base-url-variable",
        ],
    )
    def test_a_selector_never_stands_in_for_a_missing_stored_server(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        options: tuple[str, ...],
        env: dict[str, str],
    ) -> None:
        seed.without_prefs(_BASE, token=EXPIRED)

        result = sbplus(*options, *_LIST, env=env)

        assert result.exit_code == 2
        assert _NO_STORED_SERVER in result.flat_stderr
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
        _SUPPLIED,
        ids=["flag", "environment"],
    )
    def test_a_differing_supplied_secret_is_refused_before_any_request(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        options: tuple[str, ...],
        env: dict[str, str],
    ) -> None:
        credential = seed.credential(token=EXPIRED, client_secret=_CACHED_SECRET)
        before = cache_files(seed)

        result = sbplus(*options, *_LIST, env=env)

        _assert_refused(result, broker, credential, "sand")
        assert _NOT_BOUND in result.flat_stderr
        assert cache_files(seed) == before

    @pytest.mark.parametrize(
        ("options", "env"),
        [
            (
                ("--base-url", _PROD_API, "--client-id", _OTHER_CLIENT),
                {"SMARTBROKER_CLIENT_SECRET": _SUPPLIED_SECRET},
            ),
            (
                ("--client-secret", _SUPPLIED_SECRET),
                {
                    "SMARTBROKER_BASE_URL": _PROD_API,
                    "SMARTBROKER_CLIENT_ID": _OTHER_CLIENT,
                },
            ),
        ],
        ids=["selector-flags", "selector-environment"],
    )
    def test_a_credential_picked_by_its_selectors_refuses_a_differing_secret(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        options: tuple[str, ...],
        env: dict[str, str],
    ) -> None:
        seed.credential(token=EXPIRED, client_secret=_SUPPLIED_SECRET)
        other = seed.credential(
            "prod",
            client_id=_OTHER_CLIENT,
            active=False,
            token=EXPIRED,
            client_secret=_CACHED_SECRET,
        )
        before = cache_files(seed)

        result = sbplus(*options, *_LIST, env=env)

        _assert_refused(result, broker, other, "prod")
        assert cache_files(seed) == before

    def test_a_secret_exported_for_one_credential_never_reaches_the_next_active_one(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.credential(token=EXPIRED, client_secret=_SUPPLIED_SECRET)
        other = seed.credential(
            "prod",
            client_id=_OTHER_CLIENT,
            active=False,
            token=EXPIRED,
            client_secret=_CACHED_SECRET,
        )
        exported = {"SMARTBROKER_CLIENT_SECRET": _SUPPLIED_SECRET}
        assert sbplus("auth", "use", "prod", env=exported).exit_code == 0

        result = sbplus(*_LIST, env=exported)

        _assert_refused(result, broker, other, "prod")
        assert _stored(seed, other).client_secret == _CACHED_SECRET

    @pytest.mark.parametrize(
        ("options", "env"),
        [
            (("--client-secret", _CACHED_SECRET), {}),
            ((), {"SMARTBROKER_CLIENT_SECRET": _CACHED_SECRET}),
        ],
        ids=["flag", "environment"],
    )
    def test_a_supplied_secret_equal_to_the_cached_one_is_accepted(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        options: tuple[str, ...],
        env: dict[str, str],
    ) -> None:
        credential = seed.credential(token=EXPIRED, client_secret=_CACHED_SECRET)
        broker.on("GET", _PORTFOLIOS_PATH, json=[])

        result = sbplus(*options, *_LIST, env=env)

        assert result.exit_code == 0, result.output
        assert [form["client_secret"] for form in broker.oauth.forms()] == [
            _CACHED_SECRET
        ]
        assert _stored(seed, credential).client_secret == _CACHED_SECRET

    def test_a_non_ascii_secret_is_compared_rather_than_crashing(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = seed.credential(token=EXPIRED, client_secret=_NON_ASCII_SECRET)

        result = sbplus("--client-secret", _SUPPLIED_SECRET, *_LIST)

        _assert_refused(result, broker, credential, "sand")

    def test_an_undecodable_exported_secret_is_refused_rather_than_crashing(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        # Given an exported secret holding bytes that are not UTF-8
        credential = seed.credential(token=EXPIRED, client_secret=_CACHED_SECRET)

        # When a command runs with it
        result = sbplus(*_LIST, env={"SMARTBROKER_CLIENT_SECRET": _UNDECODABLE_SECRET})

        # Then it is the usual refusal, and no part of the value is shown
        _assert_refused(result, broker, credential, "sand")
        assert _UNDECODABLE_PREFIX not in result.output
        assert _UNDECODABLE_PREFIX not in result.stderr

    @pytest.mark.parametrize(
        ("options", "env"),
        _SUPPLIED,
        ids=["flag", "environment"],
    )
    def test_a_supplied_secret_is_refused_for_a_credential_without_one(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        options: tuple[str, ...],
        env: dict[str, str],
    ) -> None:
        credential = seed.credential(token=EXPIRED, client_secret=None)

        result = sbplus(*options, *_LIST, env=env)

        _assert_refused(result, broker, credential, "sand")
        assert _NONE_CACHED in result.flat_stderr
        assert _stored(seed, credential).client_secret is None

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

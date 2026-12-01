"""The bearer refresh behind ``sbplus auth refresh``: where it goes, what it keeps.

The happy path, the selector refusal against an exported environment and
the rotation of a client secret are pinned in
``test_cli_refresh_bearer_integration.py``; this file covers the rest of
the refresh contract.
"""

from __future__ import annotations

import logging

import pytest

from tests._fake_broker import (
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

_BASE_URL = "https://api.example.com"
_CACHED_SECRET = "cli-secret"  # pragma: allowlist secret
_SUPPLIED_SECRET = "ctx-secret"  # pragma: allowlist secret
# The documented parent logger: module paths below it are internal.
_SDK_LOGGER = "smartbroker_plus_sdk"


def _assert_refused(
    result: CliResult, broker: FakeBroker, credential: SeededCredential
) -> None:
    stderr = result.flat_stderr
    assert result.exit_code == 2, result.output
    assert broker.requests == []
    assert f"{credential.alias} ({credential.client_id} @ {_BASE_URL})" in stderr
    assert f"sbplus auth refresh {credential.alias} --rotate-client-secret" in stderr
    assert _SUPPLIED_SECRET not in result.output
    assert _CACHED_SECRET not in result.output


def _seed(
    seed: Seeder,
    *,
    alias: str = "sand",
    active: bool = True,
    client_secret: str | None = _CACHED_SECRET,
) -> SeededCredential:
    return seed.credential(
        "sand",
        base_url=_BASE_URL,
        client_id=f"{alias}-client",
        alias=alias,
        active=active,
        token=EXPIRED,
        client_secret=client_secret,
    )


class TestRefreshBearer:
    def test_keeps_the_client_secret_and_replaces_the_bearer_under_its_key(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = _seed(seed)

        result = sbplus("auth", "refresh")

        assert result.exit_code == 0, result.output
        assert seed.cached_keys() == [credential.key]
        stored = seed.token(credential)
        assert stored is not None
        assert stored.access_token == broker.oauth.latest.access_token
        assert stored.refresh_token == broker.oauth.latest.refresh_token
        assert stored.client_secret == _CACHED_SECRET

    def test_presents_the_cached_refresh_token(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = _seed(seed)

        sbplus("auth", "refresh")

        assert broker.oauth.forms() == [
            {
                "grant_type": "refresh_token",
                "refresh_token": credential.refresh_token,
                "client_id": credential.client_id,
                "client_secret": _CACHED_SECRET,
            }
        ]

    def test_a_refused_refresh_exits_eleven_and_keeps_the_cached_pair(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = _seed(seed)
        broker.oauth.reject_refresh()

        result = sbplus("auth", "refresh")

        assert result.exit_code == 11
        stored = seed.token(credential)
        assert stored is not None
        assert stored.access_token == credential.access_token

    def test_a_global_env_naming_another_server_is_refused(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _seed(seed)
        before = cache_files(seed)

        result = sbplus("--env", "prod", "auth", "refresh")

        assert result.exit_code == 2, result.output
        assert "was issued by" in result.flat_stderr
        assert broker.requests == []
        assert cache_files(seed) == before

    def test_logs_the_refresh_at_debug(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        credential = _seed(seed)

        with caplog.at_level(logging.DEBUG, logger=_SDK_LOGGER):
            sbplus("auth", "refresh")

        refreshed = [
            record.levelno
            for record in caplog.records
            if record.getMessage() == f"refreshed bearer for {credential.key}"
        ]
        assert refreshed == [logging.DEBUG]


class TestClientSecretPrecedence:
    def test_a_supplied_secret_is_refused_for_another_credential(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _seed(seed, alias="active")
        other = _seed(seed, alias="other", active=False)
        before = cache_files(seed)

        result = sbplus("--client-secret", _SUPPLIED_SECRET, "auth", "refresh", "other")

        _assert_refused(result, broker, other)
        assert cache_files(seed) == before

    @pytest.mark.parametrize(
        "cached", [_CACHED_SECRET, None], ids=["differing", "unbound"]
    )
    @pytest.mark.parametrize("argv", [(), ("active",)], ids=["active", "alias"])
    @pytest.mark.parametrize(
        ("options", "env"),
        [
            (("--client-secret", _SUPPLIED_SECRET), {}),
            ((), {"SMARTBROKER_CLIENT_SECRET": _SUPPLIED_SECRET}),
        ],
        ids=["flag", "environment"],
    )
    def test_without_rotation_an_unbound_supplied_secret_is_refused(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        cached: str | None,
        argv: tuple[str, ...],
        options: tuple[str, ...],
        env: dict[str, str],
    ) -> None:
        credential = _seed(seed, alias="active", client_secret=cached)
        before = cache_files(seed)

        result = sbplus(*options, "auth", "refresh", *argv, env=env)

        _assert_refused(result, broker, credential)
        assert cache_files(seed) == before

    def test_a_supplied_secret_equal_to_the_cached_one_refreshes(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = _seed(seed)

        result = sbplus("--client-secret", _CACHED_SECRET, "auth", "refresh")

        assert result.exit_code == 0, result.output
        assert [form["client_secret"] for form in broker.oauth.forms()] == [
            _CACHED_SECRET
        ]
        stored = seed.token(credential)
        assert stored is not None
        assert stored.client_secret == _CACHED_SECRET

    def test_refuses_when_no_secret_is_known(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _seed(seed, client_secret=None)

        result = sbplus("auth", "refresh")

        assert result.exit_code == 2
        assert "No client secret is cached for this credential." in result.stderr
        assert broker.requests == []

    def test_a_secret_is_not_supplied_to_a_credential_that_has_none(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _seed(seed, alias="active")
        _seed(seed, alias="other", active=False, client_secret=None)

        result = sbplus("--client-secret", _SUPPLIED_SECRET, "auth", "refresh", "other")

        assert result.exit_code == 2
        assert "No client secret is cached" in result.stderr
        assert broker.requests == []

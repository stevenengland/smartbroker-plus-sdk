"""The bearer refresh behind ``sbplus auth refresh``: where it goes, what it keeps.

The happy path, the stored-issuer rule against an exported environment and
the supplied secret for the active credential are pinned in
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
    Sbplus,
)

_BASE_URL = "https://api.example.com"
_CACHED_SECRET = "cli-secret"  # pragma: allowlist secret
_SUPPLIED_SECRET = "ctx-secret"  # pragma: allowlist secret
_SAND_TOKEN_HOST = "auth.sand.paas.winning.wocio.de"
# The documented parent logger: module paths below it are internal.
_SDK_LOGGER = "smartbroker_plus_sdk"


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

    def test_goes_to_the_stored_issuer_whatever_the_globals_select(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _seed(seed)

        result = sbplus("--env", "prod", "auth", "refresh")

        assert result.exit_code == 0, result.output
        assert [req.url.host for req in broker.oauth.token_requests] == [
            _SAND_TOKEN_HOST
        ]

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
    def test_a_supplied_secret_never_reaches_another_credential(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _seed(seed, alias="active")
        _seed(seed, alias="other", active=False)

        result = sbplus("--client-secret", _SUPPLIED_SECRET, "auth", "refresh", "other")

        assert result.exit_code == 0, result.output
        assert [form["client_secret"] for form in broker.oauth.forms()] == [
            _CACHED_SECRET
        ]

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

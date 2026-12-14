"""Which client secret ``auth login`` refreshes an expired credential with (old#881).

A supplied secret is bound only by a login that names the credential
(``--env``); a credential chosen in the picker refreshes with its cached
secret. A refresh made with the supplied secret saves that secret once the
server accepted it, and a refused one leaves the stored secret alone.
"""

from __future__ import annotations

from typing import Optional

from smartbroker_plus_sdk import (
    Environment,
    FileTokenCache,
    resolve_environment,
)
from tests._fake_broker import (
    FakeBroker,
)
from tests._fake_browser import (
    FakeBrowser,
)
from tests._seeding import (
    Seeder,
)
from tests._token_state import (
    EXPIRED,
)
from tests.cli._harness import (
    CliResult,
    Sbplus,
)

_SUPPLIED_SECRET = "supplied-secret"  # pragma: allowlist secret
_CACHED_SECRET = "cached-secret"  # pragma: allowlist secret
_SAND_CLIENT_ID = "sand-client"
_SECRET_ENV = "SMARTBROKER_CLIENT_SECRET"  # pragma: allowlist secret
_SAND_KEY = f"{resolve_environment(Environment.SAND).api_base_url}|{_SAND_CLIENT_ID}"


def _seed_expired(seed: Seeder, *, active: bool) -> None:
    seed.credential(
        "sand",
        client_id=_SAND_CLIENT_ID,
        token=EXPIRED,
        client_secret=_CACHED_SECRET,
        active=active,
    )


def _refresh_secret(broker: FakeBroker) -> str:
    form = broker.oauth.forms()[0]
    assert form["grant_type"] == "refresh_token"
    return form["client_secret"]


def _stored_secret(seed: Seeder) -> Optional[str]:
    cached = FileTokenCache(seed.cache_dir).load(_SAND_KEY)
    assert cached is not None
    return cached.client_secret


def _login_sand(sbplus: Sbplus, *args: str) -> CliResult:
    return sbplus(*args, "auth", "login", "--env", "sand")


class TestPickerRefreshSecret:
    def test_picked_active_credential_refreshes_with_its_cached_secret(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        # Given the active credential is expired and another client's secret is exported
        _seed_expired(seed, active=True)

        # When it is chosen in the picker
        result = sbplus(
            "auth", "login", input="1\n", env={_SECRET_ENV: _SUPPLIED_SECRET}
        )

        # Then its refresh carries the cached secret, which stays stored
        assert result.exit_code == 0, result.output
        assert len(broker.oauth.token_requests) == 1
        assert _refresh_secret(broker) == _CACHED_SECRET
        assert _stored_secret(seed) == _CACHED_SECRET


class TestTargetedRefreshSecret:
    def test_targeted_login_refreshes_with_the_supplied_secret_and_saves_it(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _seed_expired(seed, active=True)

        result = _login_sand(sbplus, "--client-secret", _SUPPLIED_SECRET)

        assert result.exit_code == 0, result.output
        assert len(broker.oauth.token_requests) == 1
        assert _refresh_secret(broker) == _SUPPLIED_SECRET
        assert _stored_secret(seed) == _SUPPLIED_SECRET

    def test_targeted_login_of_an_inactive_credential_uses_the_supplied_secret(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _seed_expired(seed, active=False)

        result = _login_sand(sbplus, "--client-secret", _SUPPLIED_SECRET)

        assert result.exit_code == 0, result.output
        assert _refresh_secret(broker) == _SUPPLIED_SECRET
        assert _stored_secret(seed) == _SUPPLIED_SECRET

    def test_targeted_login_without_a_supplied_secret_keeps_the_cached_one(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _seed_expired(seed, active=True)

        result = _login_sand(sbplus)

        assert result.exit_code == 0, result.output
        assert _refresh_secret(broker) == _CACHED_SECRET
        assert _stored_secret(seed) == _CACHED_SECRET

    def test_a_refused_refresh_and_login_leave_the_stored_secret_alone(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given the server refuses both the refresh and the browser login
        _seed_expired(seed, active=True)
        broker.oauth.reject_refresh()
        broker.oauth.reject_code()

        # When a targeted login supplies another secret
        result = _login_sand(
            sbplus,
            "--redirect-uri",
            browser.redirect_uri,
            "--client-secret",
            _SUPPLIED_SECRET,
        )

        # Then nothing was accepted, so the cached secret is still stored
        assert result.exit_code != 0
        assert _refresh_secret(broker) == _SUPPLIED_SECRET
        assert _stored_secret(seed) == _CACHED_SECRET

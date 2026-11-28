"""Behavioral tests for the `sbplus auth refresh` command.

Covers the active-credential default path and error handling when no
active credential is set or its cached token is missing. The alias
selector behavior lives in ``test_cli_auth_refresh_alias.py``.
"""

from smartbroker_plus_sdk import ActiveCredential, ActiveCredentialStore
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

_BASE_URL = "http://api.example.com"
_CLIENT_ID = "active-client"
_ALIAS = "example"
_AUTH_BASE = "https://auth.example.com/realms/example"


def _seed_active(seed: Seeder) -> SeededCredential:
    return seed.custom_server(
        _AUTH_BASE,
        base_url=_BASE_URL,
        client_id=_CLIENT_ID,
        alias=_ALIAS,
        token=EXPIRED,
    )


class TestAuthRefreshActiveCredential:
    def test_refresh_persists_new_bearer_for_active_credential(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = _seed_active(seed)

        result = sbplus("auth", "refresh")

        assert result.exit_code == 0, result.output
        assert f"Refreshed {_ALIAS} ({_CLIENT_ID} @ {_BASE_URL})" in result.output
        stored = seed.token(credential)
        assert stored is not None
        assert stored.access_token == broker.oauth.latest.access_token


class TestAuthRefreshExpiredRefreshToken:
    def test_refresh_token_rejection_exits_eleven_with_login_pointer(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _seed_active(seed)
        broker.oauth.reject_refresh()

        result = sbplus("auth", "refresh")

        flat = result.flat
        assert result.exit_code == 11
        assert f"'sbplus auth logout {_ALIAS}'" in flat
        assert "auth login'" in flat


class TestAuthRefreshErrors:
    def test_no_active_credential_exits_with_error(
        self, sbplus: Sbplus, broker: FakeBroker
    ) -> None:
        result = sbplus("auth", "refresh")

        assert result.exit_code == 1
        assert "No active credential. Run 'sbplus auth login' first." in result.stderr
        assert broker.requests == []

    def test_active_credential_without_cached_token_exits_with_error(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        ActiveCredentialStore(seed.cache_dir).save(
            ActiveCredential(base_url=_BASE_URL, client_id=_CLIENT_ID)
        )

        result = sbplus("auth", "refresh")

        assert result.exit_code == 1
        assert "No cached credentials" in result.output
        assert broker.requests == []

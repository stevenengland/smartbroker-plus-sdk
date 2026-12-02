"""Which refusal wins when a command meets more than one.

A missing token, a missing authorization server, a selector naming another
server and a supplied secret that is not the bound one can all apply to one
run. Each command reports them in a fixed order, and a refusal leaves every
store as it was and sends nothing.
"""

from __future__ import annotations

from smartbroker_plus_sdk import FileTokenCache
from tests._fake_broker import (
    FakeBroker,
)
from tests._seeding import (
    Seeder,
)
from tests._token_state import (
    EXPIRED,
)
from tests.cli._harness import (
    Sbplus,
)
from tests.cli._selector_conflict import (
    PROD_AUTH_BASE,
    SAND_AUTH_BASE,
    cache_files,
    selector_conflict,
)

_CLIENT_ID = "test-client"
_SAND_URL = "https://api.sand.paas.winning.wocio.de"
_PROD_URL = "https://api.smartbrokerplus.de"
_BASE = "http://api.example.com"
_LIST = ("portfolios", "list")
_SUPPLIED_SECRET = "supplied-secret"  # pragma: allowlist secret
_BOUND_SECRET = "bound-secret"  # pragma: allowlist secret
_NO_TOKEN = (
    "Authentication Error: No cached credentials. Run 'sbplus auth login' first."
)
_NO_STORED_SERVER = (
    "Configuration Error: No authorization server is stored for this credential."
)
_NOT_BOUND = "is not the one bound to"
_SAND_REFUSED = selector_conflict(
    f"sand ({_CLIENT_ID} @ {_SAND_URL})", SAND_AUTH_BASE, PROD_AUTH_BASE
)
_PROD_REFUSED = selector_conflict(
    f"prod ({_CLIENT_ID} @ {_PROD_URL})", PROD_AUTH_BASE, SAND_AUTH_BASE
)


def _without_token(seed: Seeder) -> None:
    """Seed the active sand credential with preferences but no token."""
    sand = seed.credential("sand", client_secret=_BOUND_SECRET)
    FileTokenCache(seed.cache_dir).delete(sand.key)


class TestDataCommand:
    def test_a_missing_token_is_reported_before_a_conflicting_selector(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _without_token(seed)

        result = sbplus("--env", "prod", *_LIST)

        assert result.exit_code == 2, result.output
        assert _NO_TOKEN in result.flat_stderr
        assert "was issued by" not in result.flat_stderr
        assert broker.requests == []

    def test_a_conflicting_selector_is_reported_before_a_differing_secret(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.credential("sand", token=EXPIRED, client_secret=_BOUND_SECRET)
        before = cache_files(seed)

        result = sbplus("--env", "prod", "--client-secret", _SUPPLIED_SECRET, *_LIST)

        assert result.exit_code == 2, result.output
        assert _SAND_REFUSED in result.flat_stderr
        assert _NOT_BOUND not in result.flat_stderr
        assert broker.requests == []
        assert cache_files(seed) == before

    def test_a_missing_server_is_reported_before_a_differing_secret(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.without_prefs(_BASE, token=EXPIRED, client_secret=_BOUND_SECRET)
        before = cache_files(seed)

        result = sbplus("--client-secret", _SUPPLIED_SECRET, *_LIST)

        assert result.exit_code == 2, result.output
        assert _NO_STORED_SERVER in result.flat_stderr
        assert _NOT_BOUND not in result.flat_stderr
        assert broker.requests == []
        assert cache_files(seed) == before


class TestAuthRefresh:
    def test_a_missing_token_is_reported_before_a_conflicting_selector(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _without_token(seed)

        result = sbplus("--env", "prod", "auth", "refresh", "sand")

        assert result.exit_code == 1, result.output
        assert (
            f"No cached credentials for sand ({_CLIENT_ID} @ {_SAND_URL})"
            in result.flat_stderr
        )
        assert "was issued by" not in result.flat_stderr
        assert broker.requests == []

    def test_a_differing_secret_is_reported_before_a_missing_server(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.without_prefs(_BASE, token=EXPIRED, client_secret=_BOUND_SECRET)
        before = cache_files(seed)

        result = sbplus("--client-secret", _SUPPLIED_SECRET, "auth", "refresh")

        assert result.exit_code == 2, result.output
        assert _NOT_BOUND in result.flat_stderr
        assert _NO_STORED_SERVER not in result.flat_stderr
        assert broker.requests == []
        assert cache_files(seed) == before


class TestLogoutAll:
    def test_every_selector_is_checked_before_any_secret(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.credential("sand", client_secret=_BOUND_SECRET)
        seed.credential("prod", active=False, client_secret=_SUPPLIED_SECRET)
        before = cache_files(seed)

        result = sbplus(
            "--env",
            "sand",
            "--client-secret",
            _SUPPLIED_SECRET,
            "auth",
            "logout",
            "--all",
        )

        assert result.exit_code == 2, result.output
        assert _PROD_REFUSED in result.flat_stderr
        assert _NOT_BOUND not in result.flat_stderr
        assert broker.requests == []
        assert cache_files(seed) == before


class TestLoginPicker:
    def test_a_valid_token_activates_before_the_stored_server_is_read(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        sand = seed.credential("sand", active=False)
        seed.prefs_row(sand.key, "staging", None, "sand")

        result = sbplus("auth", "login", input="1\n")

        assert result.exit_code == 0, result.output
        active = seed.active()
        assert active is not None
        assert active.client_id == _CLIENT_ID
        assert broker.requests == []

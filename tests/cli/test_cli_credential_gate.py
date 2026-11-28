"""The credential gate: what a command says when no credential can serve it."""

from __future__ import annotations

from smartbroker_plus_sdk import ActiveCredential, ActiveCredentialStore
from tests._fake_broker import (
    B2B,
    FakeBroker,
)
from tests._fake_browser import (
    FakeBrowser,
)
from tests._seeding import (
    CLIENT_ID,
    CLIENT_SECRET,
    Seeder,
)
from tests.cli._harness import (
    Sbplus,
)

_ZERO_MSG = "No credential configured. Run 'sbplus auth login' to get started."
_INACTIVE_MSG = "No active credential. Run 'sbplus auth use <alias>' to select one."
_AUTH_USE_ZERO_MSG = "No credentials to switch to. Run 'sbplus auth login' first."
_SAND_URL = "https://api.sand.paas.winning.wocio.de"


class TestDataCommandGate:
    def test_an_empty_cache_exits_two_with_the_zero_credential_message(
        self, sbplus: Sbplus, broker: FakeBroker
    ) -> None:
        result = sbplus("portfolios", "list")

        assert result.exit_code == 2
        assert _ZERO_MSG in result.stderr
        assert broker.requests == []

    def test_a_cache_without_an_active_pointer_names_auth_use(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.credential(active=False)

        result = sbplus("portfolios", "list")

        assert result.exit_code == 2
        assert _INACTIVE_MSG in result.stderr
        assert broker.requests == []

    def test_an_active_pointer_without_a_cached_pair_names_auth_login(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        ActiveCredentialStore(seed.cache_dir).save(
            ActiveCredential(base_url=_SAND_URL, client_id=CLIENT_ID)
        )

        result = sbplus("portfolios", "list")

        assert result.exit_code == 2
        assert "No cached credentials. Run 'sbplus auth login' first." in (
            result.stderr
        )
        assert broker.requests == []

    def test_an_active_credential_passes_the_gate(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.credential()
        listed = broker.on("GET", f"{B2B}/portfolios", json=[])

        result = sbplus("portfolios", "list")

        assert result.exit_code == 0, result.output
        assert listed.hits == 1


class TestLoginBypassesTheGate:
    def test_auth_login_on_an_empty_cache_logs_in(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        result = sbplus(
            "--redirect-uri",
            browser.redirect_uri,
            "--client-id",
            CLIENT_ID,
            "--client-secret",
            CLIENT_SECRET,
            "auth",
            "login",
            "--env",
            "sand",
            input="y\n\n",
        )

        assert result.exit_code == 0, result.output
        assert _ZERO_MSG not in result.output
        assert seed.active() == ActiveCredential(
            base_url=_SAND_URL, client_id=CLIENT_ID
        )


class TestAuthUseGate:
    def test_an_empty_cache_has_nothing_to_switch_to(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        result = sbplus("auth", "use", "sand")

        assert result.exit_code == 2
        assert _AUTH_USE_ZERO_MSG in result.stderr
        assert seed.active() is None

    def test_a_cached_credential_without_an_active_pointer_can_be_selected(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.credential(active=False)

        result = sbplus("auth", "use", "sand")

        assert result.exit_code == 0, result.output
        assert seed.active() == ActiveCredential(
            base_url=_SAND_URL, client_id=CLIENT_ID
        )

"""Network-boundary integration tests for the CLI's bearer refresh.

These tests drive real CLI commands through the genuine refresh path; only
the network is fake. They prove an expired bearer is refreshed before an
order request (PRD #337 User Story 1) and that ``auth refresh`` resolves each
credential's own authorization server.
"""

import pytest

from tests._fake_broker import (
    B2B,
    FakeBroker,
)
from tests._recorded_requests import (
    form_of,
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
_CACHED_SECRET = "cli-secret"  # pragma: allowlist secret
_SAND_AUTH_HOST = "auth.sand.paas.winning.wocio.de"
_SAND_TOKEN_PATH = "/realms/smartbroker/protocol/openid-connect/token"
_CANCEL_PATH = f"{B2B}/portfolios/P1/orders/ord-1"


def _seed_active(seed: Seeder, alias: str = "sand") -> SeededCredential:
    return seed.credential(
        "sand",
        base_url=_BASE_URL,
        client_id="active-client",
        alias=alias,
        token=EXPIRED,
        client_secret=_CACHED_SECRET,
    )


def _seed_named(seed: Seeder) -> SeededCredential:
    return seed.credential(
        "sand",
        base_url=_BASE_URL,
        client_id="named-client",
        alias="named",
        active=False,
        token=EXPIRED,
        client_secret=_CACHED_SECRET,
    )


class TestBearerRefreshReachesCommand:
    def test_expired_bearer_order_command_refreshes_and_succeeds(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _seed_active(seed)
        cancel = broker.on("DELETE", _CANCEL_PATH, status=204)

        result = sbplus("orders", "cancel", "ord-1", "--portfolio", "P1")

        assert result.exit_code == 0, result.output
        assert cancel.hits == 1
        assert cancel.requests[0].headers["Authorization"] == (
            f"Bearer {broker.oauth.latest.access_token}"
        )

    def test_refreshed_bearer_is_persisted_to_cache(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = _seed_active(seed)
        broker.on("DELETE", _CANCEL_PATH, status=204)

        result = sbplus("orders", "cancel", "ord-1", "--portfolio", "P1")

        assert result.exit_code == 0, result.output
        stored = seed.token(credential)
        assert stored is not None
        assert stored.access_token == broker.oauth.latest.access_token
        assert stored.client_secret == _CACHED_SECRET


class TestAuthRefreshRealClientFactory:
    def test_named_alias_refresh_resolves_endpoints_from_prefs(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = _seed_named(seed)

        result = sbplus("auth", "refresh", "named")

        assert result.exit_code == 0, result.output
        assert "Refreshed" in result.output
        assert [req.url.host for req in broker.oauth.token_requests] == [
            _SAND_AUTH_HOST
        ]
        stored = seed.token(credential)
        assert stored is not None
        assert stored.access_token == broker.oauth.latest.access_token

    def test_named_alias_refresh_ignores_an_exported_environment(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _seed_named(seed)

        result = sbplus("auth", "refresh", "named", env={"SMARTBROKER_ENV": "prod"})

        assert result.exit_code == 0, result.output
        assert [req.url.host for req in broker.oauth.token_requests] == [
            _SAND_AUTH_HOST
        ]

    def test_a_row_without_a_stored_issuer_is_not_refreshed_via_globals(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.without_prefs(_BASE_URL, client_id="active-client", token=EXPIRED)

        result = sbplus("auth", "refresh", env={"SMARTBROKER_ENV": "prod"})

        assert result.exit_code == 2
        assert broker.requests == []
        assert "No authorization server is stored" in result.flat


class TestAuthRefreshTokenEndpointServerFault:
    def test_refresh_exits_with_the_server_error_code(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _seed_named(seed)
        down = broker.on(
            "POST",
            _SAND_TOKEN_PATH,
            status=503,
            content=b"<html><body>Down for maintenance</body></html>",
            headers={"content-type": "text/html"},
        )

        result = sbplus("auth", "refresh", "named")

        assert result.exit_code == 5
        assert down.hits == 1


class TestAuthRefreshSuppliedSecret:
    """A supplied secret reaches the active credential however it is named."""

    @pytest.mark.parametrize("argv", [(), ("active",)])
    def test_the_active_credential_refreshes_with_the_supplied_secret(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        argv: tuple[str, ...],
    ) -> None:
        _seed_active(seed, alias="active")

        result = sbplus("--client-secret", "rotated-secret", "auth", "refresh", *argv)

        assert result.exit_code == 0, result.output
        assert [
            form_of(req)["client_secret"] for req in broker.oauth.token_requests
        ] == ["rotated-secret"]

"""``sbplus auth logout`` ends the server session of every credential it removes.

Only the network is fake: each revoke is observed as the logout request that
reached the credential's own authorization server, carrying its own refresh
token and cached secret.
"""

from __future__ import annotations

import pytest

from tests._fake_broker import (
    FakeBroker,
)
from tests._recorded_requests import (
    form_of,
)
from tests._seeding import (
    NamedEnv,
    SeededCredential,
    Seeder,
)
from tests._token_state import (
    session_ending_in,
)
from tests.cli._harness import (
    Sbplus,
)

_CLIENT_ID = "test-client"
_SAND_LOGOUT = (
    "https://auth.sand.paas.winning.wocio.de/realms/smartbroker"
    "/protocol/openid-connect/logout"
)
_PROD_LOGOUT = (
    "https://secure.smartbrokerplus.de/realms/smartbroker"
    "/protocol/openid-connect/logout"
)
_REFUSED = 400
_THREE_DAYS = 3


def _credential(
    seed: Seeder, env: NamedEnv, *, active: bool = False
) -> SeededCredential:
    return seed.credential(env, client_secret=f"secret-{env}", active=active)


def _revokes(broker: FakeBroker) -> dict[str, dict[str, str]]:
    return {str(req.url): form_of(req) for req in broker.oauth.logout_requests}


def _assert_revoked_with_its_own_pair(form: dict[str, str], env: str) -> None:
    assert form["client_id"] == _CLIENT_ID
    assert form["client_secret"] == f"secret-{env}"
    assert form["refresh_token"] == f"refresh-{env}"


class TestRevokesEveryRemovedCredential:
    def test_the_active_credential_is_revoked_with_its_own_secret(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        prod = _credential(seed, "prod", active=True)

        result = sbplus("auth", "logout")

        assert result.exit_code == 0, result.output
        revokes = _revokes(broker)
        assert list(revokes) == [_PROD_LOGOUT]
        _assert_revoked_with_its_own_pair(revokes[_PROD_LOGOUT], "prod")
        assert seed.token(prod) is None

    def test_a_named_alias_is_revoked(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _credential(seed, "sand", active=True)
        prod = _credential(seed, "prod")

        result = sbplus("auth", "logout", "prod")

        assert result.exit_code == 0, result.output
        revokes = _revokes(broker)
        assert list(revokes) == [_PROD_LOGOUT]
        _assert_revoked_with_its_own_pair(revokes[_PROD_LOGOUT], "prod")
        assert seed.token(prod) is None

    def test_all_revokes_every_cached_credential(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _credential(seed, "sand", active=True)
        _credential(seed, "prod")

        result = sbplus("auth", "logout", "--all")

        assert result.exit_code == 0, result.output
        revokes = _revokes(broker)
        assert sorted(revokes) == sorted([_SAND_LOGOUT, _PROD_LOGOUT])
        _assert_revoked_with_its_own_pair(revokes[_SAND_LOGOUT], "sand")
        _assert_revoked_with_its_own_pair(revokes[_PROD_LOGOUT], "prod")
        assert seed.cached_keys() == []


class TestRefusedRevoke:
    @pytest.mark.parametrize("args", [(), ("prod",), ("--all",)])
    def test_a_refusal_warns_on_stderr_and_still_removes_locally(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        args: tuple[str, ...],
    ) -> None:
        broker.oauth.logout_status = _REFUSED
        prod = _credential(seed, "prod", active=True)

        result = sbplus("auth", "logout", *args)

        assert result.exit_code == 0, result.output
        assert "could not end the server session" in result.stderr
        assert "prod" in result.stderr
        assert "could not end" not in result.stdout
        assert seed.token(prod) is None

    def test_an_accepted_revoke_prints_no_warning(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _credential(seed, "prod", active=True)

        result = sbplus("auth", "logout")

        assert broker.oauth.logout_requests
        assert "could not end the server session" not in result.output


class TestNoNearEndNotice:
    def test_logging_out_near_the_session_end_prints_no_reminder_to_log_out(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.credential("prod", token=session_ending_in(_THREE_DAYS))

        result = sbplus("auth", "logout")

        assert result.exit_code == 0, result.output
        assert "Your session ends on" not in result.output

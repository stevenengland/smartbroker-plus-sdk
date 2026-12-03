"""``auth refresh`` and the token row's issuer binding.

A refresh, a data command and a logout act on the token row they read, and
judge the selectors against the server that row binds. A secret rotation
sends its new secret only to the server of the row it read.
"""

import time
from typing import Callable

import httpx
import pytest

from smartbroker_plus_sdk import CachedToken, FileTokenCache
from tests._fake_broker import (
    FakeBroker,
)
from tests._seeding import (
    SeededCredential,
    Seeder,
)
from tests._token_state import (
    EXPIRED,
    FRESH,
    TokenState,
)
from tests.cli._cache_race import (
    after_first_row_read,
    before_row_read,
)
from tests.cli._harness import (
    Sbplus,
)
import tests.cli._refresh_support as refresh_support
from tests.cli._selector_conflict import (
    SAND_AUTH_BASE,
    selector_conflict,
)


class TestALoginDuringAnAuthRefreshIsKept:
    """``auth refresh`` writes only over the row it started from."""

    def test_a_newer_login_is_not_overwritten_by_the_refresh(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        # Given a login at a custom server lands while a refresh is in flight
        credential = refresh_support.seed_active(seed)
        newer_login = CachedToken(
            access_token="newer-login-access",
            refresh_token="newer-login-refresh",
            expires_at=time.time() + 3600,
            client_secret="newer-login-secret",  # pragma: allowlist secret
            issuer="https://auth.example.com/realms/myapp",
            alias="newer",
        )

        def _login_lands(request: httpx.Request) -> httpx.Response:
            FileTokenCache(seed.cache_dir).save(credential.key, newer_login)
            return broker.oauth.answer(request)

        broker.on("POST", refresh_support.SAND_TOKEN_PATH, answer=_login_lands)

        # When the refresh completes
        result = sbplus("auth", "refresh")

        # Then the newer login's row is still the cached one
        assert result.exit_code == 0, result.output
        assert seed.token(credential) == newer_login


_CUSTOM_AUTH = "https://auth.example.com/realms/myapp"
_CUSTOM_SECRET = "secret-of-custom"  # pragma: allowlist secret
_CUSTOM_LABEL = f"auth.example.com (active-client @ {refresh_support.BASE_URL})"


def _landing(login: Callable[[], object]) -> Callable[[FileTokenCache], None]:
    """``login`` as the change another process makes on the command's cache."""

    def land(_: FileTokenCache) -> None:
        login()

    return land


def _custom_login(seed: Seeder, token: TokenState = EXPIRED) -> SeededCredential:
    return seed.custom_server(
        _CUSTOM_AUTH,
        base_url=refresh_support.BASE_URL,
        client_id="active-client",
        token=token,
        active=False,
        client_secret=_CUSTOM_SECRET,
    )


class TestALoginAtAnotherServerAroundTheRead:
    """The selector is judged against the token row the command reads, and uses.

    Another process logs the same credential in at another server just before
    the command reads its row, or just after.
    """

    @pytest.mark.parametrize(
        ("secret", "rotate"),
        [
            pytest.param(
                ("--client-secret", refresh_support.ROTATED_SECRET),
                (refresh_support.ROTATE,),
                id="rotate",
            ),
            pytest.param((), (), id="plain"),
        ],
    )
    def test_auth_refresh_refuses_a_row_bound_to_another_server(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        secret: tuple[str, ...],
        rotate: tuple[str, ...],
    ) -> None:
        # Given the active sand credential is logged in at a custom server
        # just before the refresh, told the server is sand, reads its row
        credential = refresh_support.seed_active(seed)
        before_row_read(
            seed.cache_dir, _landing(lambda: _custom_login(seed)), credential.key
        )

        # When it runs
        result = sbplus(*secret, "--env", "sand", "auth", "refresh", *rotate)

        # Then the selector conflicts with the row it would use, and nothing
        # is sent: no new secret reaches the custom server
        assert result.exit_code == 2, result.output
        assert (
            selector_conflict(_CUSTOM_LABEL, _CUSTOM_AUTH, SAND_AUTH_BASE)
            in result.flat_stderr
        )
        assert broker.requests == []
        assert "Refreshed" not in result.output
        stored = seed.token(credential)
        assert stored is not None
        assert stored.client_secret == _CUSTOM_SECRET

    def test_a_data_command_refuses_a_row_bound_to_another_server(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
    ) -> None:
        # Given the active custom credential is logged in at sand just after
        # a data command, told the server is sand, reads its pair
        credential = _custom_login(seed, FRESH)
        seed.activate(credential)
        after_first_row_read(
            seed.cache_dir,
            _landing(lambda: refresh_support.seed_active(seed)),
            credential.key,
        )
        broker.on("DELETE", refresh_support.CANCEL_PATH, status=204)

        # When it runs
        result = sbplus(
            "--env", "sand", "orders", "cancel", "ord-1", "--portfolio", "P1"
        )

        # Then it does not run as the custom login it read
        assert result.exit_code == 2, result.output
        assert (
            selector_conflict(_CUSTOM_LABEL, _CUSTOM_AUTH, SAND_AUTH_BASE)
            in result.flat_stderr
        )
        assert broker.requests == []

    def test_logout_refuses_a_row_bound_to_another_server(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
    ) -> None:
        # Given the active sand credential is logged in at a custom server
        # just before a logout, told the server is sand, reads its row
        credential = refresh_support.seed_active(seed)
        before_row_read(
            seed.cache_dir, _landing(lambda: _custom_login(seed)), credential.key
        )

        # When it runs
        result = sbplus("--env", "sand", "auth", "logout")

        # Then nothing is revoked or removed
        assert result.exit_code == 2, result.output
        assert (
            selector_conflict(_CUSTOM_LABEL, _CUSTOM_AUTH, SAND_AUTH_BASE)
            in result.flat_stderr
        )
        assert broker.requests == []
        assert seed.token(credential) is not None


class TestARotationWhoseCredentialIsReloggedMeanwhile:
    """A new secret goes only to the server of the row the rotation read."""

    @pytest.mark.parametrize("argv", [("named",), ()], ids=["alias", "active"])
    def test_a_relogin_at_another_server_never_receives_the_new_secret(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        argv: tuple[str, ...],
    ) -> None:
        # Given the named sand credential is logged in at a custom server
        # just after the rotation read its row
        credential = refresh_support.seed_named(seed)
        seed.activate(credential)

        def custom_login(_: FileTokenCache) -> None:
            seed.custom_server(
                _CUSTOM_AUTH,
                base_url=refresh_support.BASE_URL,
                client_id="named-client",
                alias="named",
                token=EXPIRED,
                active=False,
                client_secret=_CUSTOM_SECRET,
            )

        after_first_row_read(seed.cache_dir, custom_login, credential.key)

        # When the rotation runs without a selector
        result = sbplus(
            "--client-secret",
            refresh_support.ROTATED_SECRET,
            "auth",
            "refresh",
            *argv,
            refresh_support.ROTATE,
        )

        # Then only sand, which issued the pair the rotation read, gets the
        # new secret, the newer custom login is kept, and the rotation says
        # that it bound nothing
        assert result.exit_code == 1, result.output
        assert [
            (request.url.host, form["client_secret"])
            for request, form in zip(broker.oauth.token_requests, broker.oauth.forms())
        ] == [(refresh_support.SAND_AUTH_HOST, refresh_support.ROTATED_SECRET)]
        stored = seed.token(credential)
        assert stored is not None
        assert (stored.issuer, stored.client_secret) == (
            _CUSTOM_AUTH,
            _CUSTOM_SECRET,
        )
        assert "the new secret was not saved" in result.flat_stderr
        assert refresh_support.ROTATED_SECRET not in result.output

    def test_a_relogin_at_the_same_server_is_rotated(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        # Given the credential is logged in again at its own server just
        # before the rotation reads its row
        credential = refresh_support.seed_named(seed)
        before_row_read(
            seed.cache_dir,
            _landing(
                lambda: seed.credential(
                    "sand",
                    base_url=refresh_support.BASE_URL,
                    client_id="named-client",
                    alias="named",
                    active=False,
                    token=EXPIRED,
                    access_token="relogged-access",
                    client_secret=refresh_support.CACHED_SECRET,
                )
            ),
            credential.key,
        )

        # When the rotation runs
        result = sbplus(
            "--client-secret",
            refresh_support.ROTATED_SECRET,
            "auth",
            "refresh",
            "named",
            refresh_support.ROTATE,
        )

        # Then it rotates at that server, as without the other login
        assert result.exit_code == 0, result.output
        assert [
            (request.url.host, form["client_secret"])
            for request, form in zip(broker.oauth.token_requests, broker.oauth.forms())
        ] == [(refresh_support.SAND_AUTH_HOST, refresh_support.ROTATED_SECRET)]
        stored = seed.token(credential)
        assert stored is not None
        assert stored.client_secret == refresh_support.ROTATED_SECRET

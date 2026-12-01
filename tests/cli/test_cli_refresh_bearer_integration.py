"""Network-boundary integration tests for the CLI's bearer refresh.

These tests drive real CLI commands through the genuine refresh path; only
the network is fake. They prove an expired bearer is refreshed before an
order request (PRD #337 User Story 1) and that ``auth refresh`` resolves each
credential's own authorization server.
"""

import time

import httpx
import pytest

from smartbroker_plus_sdk import CachedToken, FileTokenCache
from tests._fake_broker import (
    B2B,
    Answer,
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
    FRESH,
)
from tests.cli._harness import (
    Sbplus,
)
from tests.cli._help_tree import (
    panel_rows,
)
from tests.cli._selector_conflict import (
    PROD_AUTH_BASE,
    SAND_AUTH_BASE,
    cache_files,
    selector_conflict,
)

_BASE_URL = "http://api.example.com"
_CACHED_SECRET = "cli-secret"  # pragma: allowlist secret
_SAND_AUTH_HOST = "auth.sand.paas.winning.wocio.de"
_SAND_TOKEN_PATH = "/realms/smartbroker/protocol/openid-connect/token"
_CANCEL_PATH = f"{B2B}/portfolios/P1/orders/ord-1"
_ROTATED_SECRET = "rotated-secret"  # pragma: allowlist secret
_ROTATE = "--rotate-client-secret"
_ACTIVE_LABEL = f"sand (active-client @ {_BASE_URL})"
_NAMED_LABEL = f"named (named-client @ {_BASE_URL})"


def _seed_active(seed: Seeder, alias: str = "sand") -> SeededCredential:
    return seed.credential(
        "sand",
        base_url=_BASE_URL,
        client_id="active-client",
        alias=alias,
        token=EXPIRED,
        client_secret=_CACHED_SECRET,
    )


def _seed_named(
    seed: Seeder, client_secret: str | None = _CACHED_SECRET
) -> SeededCredential:
    return seed.credential(
        "sand",
        base_url=_BASE_URL,
        client_id="named-client",
        alias="named",
        active=False,
        token=EXPIRED,
        client_secret=client_secret,
    )


def _option_help(rows: list[str], option: str) -> str:
    """The help text of ``option``, its continuation rows joined."""
    found: list[str] = []
    inside = False
    for row in rows:
        words = row.split()
        if words and words[0].startswith("-"):
            inside = words[0] == option
            words = words[1:]
        if inside:
            found.extend(words)
    return " ".join(found)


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

    @pytest.mark.parametrize(
        ("argv", "label"),
        [(("named",), _NAMED_LABEL), ((), _ACTIVE_LABEL)],
        ids=["alias", "active"],
    )
    @pytest.mark.parametrize(
        ("options", "env"),
        [
            ((), {"SMARTBROKER_ENV": "prod"}),
            (("--auth-base-url", PROD_AUTH_BASE), {}),
            (("--env", "sand", "--auth-base-url", PROD_AUTH_BASE), {}),
        ],
        ids=["environment", "auth-base-url", "auth-base-url-wins-over-env"],
    )
    def test_a_selector_naming_another_server_is_refused_before_any_request(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        argv: tuple[str, ...],
        label: str,
        options: tuple[str, ...],
        env: dict[str, str],
    ) -> None:
        _seed_active(seed)
        _seed_named(seed)
        before = cache_files(seed)

        result = sbplus(*options, "auth", "refresh", *argv, env=env)

        assert result.exit_code == 2, result.output
        assert (
            selector_conflict(label, SAND_AUTH_BASE, PROD_AUTH_BASE)
            in result.flat_stderr
        )
        assert broker.requests == []
        assert cache_files(seed) == before

    @pytest.mark.parametrize("argv", [("named",), ()], ids=["alias", "active"])
    @pytest.mark.parametrize(
        ("options", "env"),
        [
            ((), {"SMARTBROKER_ENV": "sand"}),
            (("--auth-base-url", SAND_AUTH_BASE), {}),
            (("--env", "prod", "--auth-base-url", SAND_AUTH_BASE), {}),
        ],
        ids=["environment", "auth-base-url", "auth-base-url-wins-over-env"],
    )
    def test_a_selector_naming_the_own_server_refreshes_there(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        argv: tuple[str, ...],
        options: tuple[str, ...],
        env: dict[str, str],
    ) -> None:
        _seed_active(seed)
        _seed_named(seed)

        result = sbplus(*options, "auth", "refresh", *argv, env=env)

        assert result.exit_code == 0, result.output
        assert [req.url.host for req in broker.oauth.token_requests] == [
            _SAND_AUTH_HOST
        ]

    @pytest.mark.parametrize("rotate", [(), (_ROTATE,)], ids=["bound", "rotate"])
    def test_the_selector_is_refused_before_the_supplied_secret(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        rotate: tuple[str, ...],
    ) -> None:
        _seed_active(seed)
        before = cache_files(seed)

        result = sbplus(
            "--env",
            "prod",
            "auth",
            "refresh",
            *rotate,
            env={"SMARTBROKER_CLIENT_SECRET": _ROTATED_SECRET},
        )

        assert result.exit_code == 2, result.output
        assert (
            selector_conflict(_ACTIVE_LABEL, SAND_AUTH_BASE, PROD_AUTH_BASE)
            in result.flat_stderr
        )
        assert "is not the one bound to" not in result.flat_stderr
        assert broker.requests == []
        assert cache_files(seed) == before

    def test_a_row_without_a_stored_issuer_is_not_refreshed_via_globals(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.without_prefs(_BASE_URL, client_id="active-client", token=EXPIRED)

        result = sbplus("auth", "refresh", env={"SMARTBROKER_ENV": "prod"})

        assert result.exit_code == 2
        assert broker.requests == []
        assert "No authorization server is stored" in result.flat

    def test_a_secret_for_a_row_without_preferences_points_at_unsetting_it(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        # Given the active pair has no preferences row and no cached secret
        seed.without_prefs(
            _BASE_URL, client_id="active-client", token=EXPIRED, client_secret=None
        )

        # When it is refreshed with a secret supplied
        result = sbplus("--client-secret", _ROTATED_SECRET, "auth", "refresh")

        # Then the hint is one that can work: no alias resolves for a rotation
        assert result.exit_code == 2, result.output
        assert broker.requests == []
        assert (
            "Drop --client-secret or unset SMARTBROKER_CLIENT_SECRET"
            in result.flat_stderr
        )
        assert _ROTATE not in result.flat_stderr
        assert _ROTATED_SECRET not in result.output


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


class TestAuthRefreshRotatesTheClientSecret:
    """Only ``--rotate-client-secret`` binds a supplied secret to a credential."""

    @pytest.mark.parametrize("argv", [(), ("active",)], ids=["active", "alias"])
    @pytest.mark.parametrize(
        ("options", "env"),
        [
            (("--client-secret", _ROTATED_SECRET), {}),
            ((), {"SMARTBROKER_CLIENT_SECRET": _ROTATED_SECRET}),
        ],
        ids=["flag", "environment"],
    )
    def test_the_supplied_secret_is_sent_to_the_stored_server_and_saved(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        argv: tuple[str, ...],
        options: tuple[str, ...],
        env: dict[str, str],
    ) -> None:
        credential = _seed_active(seed, alias="active")

        result = sbplus(*options, "auth", "refresh", *argv, _ROTATE, env=env)

        assert result.exit_code == 0, result.output
        assert [
            (req.url.host, form_of(req)["client_secret"])
            for req in broker.oauth.token_requests
        ] == [(_SAND_AUTH_HOST, _ROTATED_SECRET)]
        stored = seed.token(credential)
        assert stored is not None
        assert stored.client_secret == _ROTATED_SECRET
        assert stored.access_token == broker.oauth.latest.access_token
        assert stored.refresh_token == broker.oauth.latest.refresh_token

    def test_a_named_credential_without_a_secret_is_bound_to_one(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _seed_active(seed)
        named = _seed_named(seed, client_secret=None)

        result = sbplus(
            "--client-secret", _ROTATED_SECRET, "auth", "refresh", "named", _ROTATE
        )

        assert result.exit_code == 0, result.output
        stored = seed.token(named)
        assert stored is not None
        assert stored.client_secret == _ROTATED_SECRET

    @pytest.mark.parametrize(
        "reject", ["session", "client"], ids=["session-ended", "bad-secret"]
    )
    def test_a_rejected_rotation_keeps_the_previous_tokens_and_secret(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        reject: str,
    ) -> None:
        credential = _seed_active(seed)
        if reject == "session":
            broker.oauth.reject_refresh()
        else:
            broker.on(
                "POST",
                _SAND_TOKEN_PATH,
                status=401,
                json={
                    "error": "invalid_client",
                    "error_description": "Invalid client or Invalid client credentials",
                },
            )

        result = sbplus("--client-secret", _ROTATED_SECRET, "auth", "refresh", _ROTATE)

        assert result.exit_code != 0
        assert len(broker.requests) == 1
        stored = seed.token(credential)
        assert stored is not None
        assert stored.client_secret == _CACHED_SECRET
        assert stored.access_token == credential.access_token
        assert stored.refresh_token == credential.refresh_token
        assert _ROTATED_SECRET not in result.output

    def test_rotation_without_a_supplied_secret_is_refused_before_any_request(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _seed_active(seed)

        result = sbplus("auth", "refresh", _ROTATE)

        assert result.exit_code == 2
        assert "Configuration Error:" in result.flat_stderr
        assert "--client-secret" in result.flat_stderr
        assert broker.requests == []

    def test_the_flag_is_listed_without_an_environment_variable(
        self, sbplus: Sbplus
    ) -> None:
        rows = panel_rows(sbplus("auth", "refresh", "--help").output, "Options")

        help_text = _option_help(rows, _ROTATE)

        assert "bind" in help_text
        assert "env var" not in help_text


_ROTATED_TOKEN = CachedToken(
    access_token="access-rotated",
    refresh_token="refresh-rotated",
    expires_at=time.time() + 3600,
    client_secret=_ROTATED_SECRET,
)


def _no_content(request: httpx.Request) -> httpx.Response:
    return httpx.Response(204)


class TestARotationDuringAnotherCommandIsKept:
    """A command that began before a rotation never writes the old pair back."""

    def _rotating(
        self, seed: Seeder, credential: SeededCredential, then: Answer
    ) -> Answer:
        """Answer with ``then`` once another process has rotated ``credential``."""

        def answer(request: httpx.Request) -> httpx.Response:
            FileTokenCache(seed.cache_dir).save(credential.key, _ROTATED_TOKEN)
            return then(request)

        return answer

    def test_a_command_that_sent_no_token_request(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = seed.credential(
            "sand", base_url=_BASE_URL, token=FRESH, client_secret=_CACHED_SECRET
        )
        broker.on(
            "DELETE", _CANCEL_PATH, answer=self._rotating(seed, credential, _no_content)
        )

        result = sbplus("orders", "cancel", "ord-1", "--portfolio", "P1")

        assert result.exit_code == 0, result.output
        assert seed.token(credential) == _ROTATED_TOKEN

    def test_a_command_that_refreshed_before_the_rotation(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = _seed_active(seed)
        broker.on(
            "DELETE", _CANCEL_PATH, answer=self._rotating(seed, credential, _no_content)
        )

        result = sbplus("orders", "cancel", "ord-1", "--portfolio", "P1")

        assert result.exit_code == 0, result.output
        assert broker.oauth.token_requests
        assert seed.token(credential) == _ROTATED_TOKEN

    def test_a_command_that_refreshed_after_the_rotation(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = _seed_active(seed)
        broker.on(
            "POST",
            _SAND_TOKEN_PATH,
            answer=self._rotating(seed, credential, broker.oauth.answer),
        )
        broker.on("DELETE", _CANCEL_PATH, status=204)

        result = sbplus("orders", "cancel", "ord-1", "--portfolio", "P1")

        assert result.exit_code == 0, result.output
        assert seed.token(credential) == _ROTATED_TOKEN

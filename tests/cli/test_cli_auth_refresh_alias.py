"""``sbplus auth refresh [<alias>]`` alias-based selector flow.

Covers acceptance criteria AC1-AC5 of slice old#402: alias resolution, the
format check that runs before any lookup, the removed ``--account`` flag,
and the canonical ``display_long`` success line.
"""

from smartbroker_plus_sdk import (
    ActiveCredential,
    ActiveCredentialStore,
    CachedToken,
)
from tests._fake_broker import (
    FakeBroker,
)
from tests._seeding import (
    CLIENT_ID,
    SeededCredential,
    Seeder,
)
from tests._token_state import (
    EXPIRED,
)
from tests.cli._harness import (
    Sbplus,
)

_SAND_URL = "https://api.sand.paas.winning.wocio.de"
_PROD_URL = "https://api.smartbrokerplus.de"
_PROD_TOKEN_HOST = "secure.smartbrokerplus.de"
_CUSTOM_AUTH_BASE = "https://idp.example.test/realms/custom"


def _prod(seed: Seeder, *, active: bool = True) -> SeededCredential:
    return seed.credential("prod", token=EXPIRED, active=active)


def _sand(seed: Seeder, *, active: bool = True) -> SeededCredential:
    return seed.credential("sand", token=EXPIRED, active=active)


def _stored(seed: Seeder, credential: SeededCredential) -> CachedToken:
    stored = seed.token(credential)
    assert stored is not None
    return stored


class TestAuthRefreshActiveDefault:
    """AC1 — no positional refreshes the active credential via display_long."""

    def test_no_positional_refreshes_active_with_canonical_line(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = _prod(seed)

        result = sbplus("auth", "refresh")

        assert result.exit_code == 0, result.output
        assert f"Refreshed prod ({CLIENT_ID} @ {_PROD_URL})" in result.output
        assert _stored(seed, credential).access_token == (
            broker.oauth.latest.access_token
        )


class TestAuthRefreshPositionalAlias:
    """AC2 — positional alias refreshes the named credential regardless of active."""

    def test_positional_prod_refreshes_prod_only(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        prod = _prod(seed, active=False)
        sand = _sand(seed)

        result = sbplus("auth", "refresh", "prod")

        assert result.exit_code == 0, result.output
        assert f"Refreshed prod ({CLIENT_ID} @ {_PROD_URL})" in result.output
        assert [req.url.host for req in broker.oauth.token_requests] == [
            _PROD_TOKEN_HOST
        ]
        assert _stored(seed, prod).access_token == broker.oauth.latest.access_token
        assert _stored(seed, sand).access_token == sand.access_token


class TestAuthRefreshRawKeyRejection:
    """AC3 — selector containing ``|`` is rejected before any store lookup."""

    def test_pipe_selector_exits_1_with_raw_key_message(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = _prod(seed)

        result = sbplus("auth", "refresh", "https://x|client")

        assert result.exit_code == 1
        assert "'https://x|client' looks like a raw cache key" in result.flat
        assert seed.active() == ActiveCredential(
            base_url=_PROD_URL, client_id=CLIENT_ID
        )
        assert _stored(seed, credential).access_token == credential.access_token
        assert broker.requests == []

    def test_format_check_runs_before_the_alias_lookup(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        _prod(seed)

        result = sbplus("auth", "refresh", "foo|bar")

        assert result.exit_code == 1
        assert "looks like a raw cache key" in result.output
        assert "No credential aliased" not in result.output


class TestAuthRefreshUnknownAlias:
    """AC4 — unknown alias surfaces the same wording as ``auth use``."""

    def test_unknown_alias_message_and_exit_1(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        _prod(seed)

        result = sbplus("auth", "refresh", "no-such-alias")

        assert result.exit_code == 1
        assert (
            "No credential aliased 'no-such-alias'. "
            "Run 'sbplus auth list' to see available aliases."
        ) in result.flat


class TestAuthRefreshAccountFlagRemoved:
    """AC5 — legacy ``--account`` flag exits 2 with the deprecation message."""

    def test_account_flag_exits_2_with_deprecation_message(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _prod(seed)

        result = sbplus("auth", "refresh", "--account", "anything")

        assert result.exit_code == 2
        assert (
            "--account is no longer accepted; pass the credential alias "
            "as a positional: 'sbplus auth refresh <alias>'"
        ) in result.flat
        assert broker.requests == []

    def test_account_flag_does_not_appear_in_help(self, sbplus: Sbplus) -> None:
        result = sbplus("auth", "refresh", "--help")

        assert result.exit_code == 0
        assert "--account" not in result.output


class TestAuthRefreshNoCachedTokenErrorUsesDisplayLong:
    """The no-cached-credentials error names the credential the canonical way."""

    def test_error_line_uses_canonical_credential_shape(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        key = f"{_PROD_URL}|{CLIENT_ID}"
        seed.prefs_row(key, "prod", None, "prod")
        ActiveCredentialStore(seed.cache_dir).save(
            ActiveCredential(base_url=_PROD_URL, client_id=CLIENT_ID)
        )

        result = sbplus("auth", "refresh")

        combined = result.flat
        assert result.exit_code == 1
        assert f"prod ({CLIENT_ID} @ {_PROD_URL})" in combined
        assert f"for {CLIENT_ID} @ {_PROD_URL}" not in combined


class TestEndedSessionNamesTheRefreshedCredential:
    """The recovery steps target the credential that failed, not the active one."""

    def test_names_the_alias_and_its_environment(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _sand(seed)
        _prod(seed, active=False)
        broker.oauth.reject_refresh("Session not active")

        result = sbplus("auth", "refresh", "prod")

        stderr = result.flat_stderr
        assert result.exit_code == 11
        assert "Run 'sbplus auth logout prod'" in stderr
        assert "'sbplus auth login --env prod'" in stderr
        assert "'sbplus auth logout'," not in stderr

    def test_verbose_keeps_the_facts_of_the_refusal(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _sand(seed)
        _prod(seed, active=False)
        broker.oauth.reject_refresh("Session not active")

        result = sbplus("-v", "auth", "refresh", "prod")

        assert result.exit_code == 11
        assert (
            "  status: 400\n"
            "  content type: application/json\n"
            '  response: {"error": "invalid_grant", "error_description": "***"}\n'
        ) in result.stderr

    def test_names_a_custom_authorization_server(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _sand(seed)
        seed.custom_server(
            _CUSTOM_AUTH_BASE,
            base_url="https://api.example.test",
            alias="custom",
            active=False,
            token=EXPIRED,
        )
        broker.oauth.reject_refresh("Session not active")

        result = sbplus("auth", "refresh", "custom")

        stderr = result.flat_stderr
        assert result.exit_code == 11
        assert "Run 'sbplus auth logout custom'" in stderr
        assert f"'sbplus --auth-base-url {_CUSTOM_AUTH_BASE} auth login'" in stderr

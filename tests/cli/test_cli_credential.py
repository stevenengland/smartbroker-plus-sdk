"""Credential aliases and cache keys as an operator meets them.

The rules behind aliases — the allowed character set, the reserved names,
the default a login suggests, the collision suffix, the short and long
labels, and how ``auth use`` resolves a name — are CLI policy with no
public spelling. Each rule is therefore pinned through the command that
applies it: ``auth login`` for validation and defaults, ``auth use`` and
``auth status`` for resolution and the long label, ``auth list`` for the
short one.
"""

from __future__ import annotations

import time
from typing import Optional

import pytest

from smartbroker_plus_sdk import ActiveCredential, CachedToken, FileTokenCache
from tests._fake_broker import (
    FakeBroker,
)
from tests._fake_browser import (
    FakeBrowser,
)
from tests._seeding import (
    CLIENT_ID,
    CLIENT_SECRET,
    NamedEnv,
    Seeder,
    api_base_of,
)
from tests.cli._harness import (
    CliResult,
    Sbplus,
)

_SAND_URL = "https://api.sand.paas.winning.wocio.de"
_PROD_URL = "https://api.smartbrokerplus.de"
_CUSTOM_API = "https://api.example.test"
_CUSTOM_AUTH = "https://sso.example.test/realms/x"
_CUSTOM_HOST = "sso.example.test"
_REDIRECT_PLACEHOLDER = "http://127.0.0.1:8799/callback"
_ATTEMPTS = 3


def _custom_login(
    sbplus: Sbplus,
    answers: str,
    *,
    redirect_uri: str = _REDIRECT_PLACEHOLDER,
    base_url: str = _CUSTOM_API,
) -> CliResult:
    return sbplus(
        "--redirect-uri",
        redirect_uri,
        "--client-id",
        CLIENT_ID,
        "--client-secret",
        CLIENT_SECRET,
        "--auth-base-url",
        _CUSTOM_AUTH,
        "--base-url",
        base_url,
        "auth",
        "login",
        input=answers,
    )


def _env_login(sbplus: Sbplus, env: str, answers: str) -> CliResult:
    return sbplus(
        "--redirect-uri",
        _REDIRECT_PLACEHOLDER,
        "--client-id",
        CLIENT_ID,
        "--client-secret",
        CLIENT_SECRET,
        "auth",
        "login",
        "--env",
        env,
        input=answers,
    )


def _rejected_every_time(typed: str) -> str:
    """Accept the persistence prompt, then type ``typed`` at every alias prompt."""
    return "".join(("y\n", f"{typed}\n" * _ATTEMPTS))


def _seed_custom_alias(seed: Seeder, index: int, alias: Optional[str]) -> None:
    seed.prefs_row(f"https://api{index}.example.test|cid", None, _CUSTOM_AUTH, alias)


class TestCacheKey:
    """The cache key is ``<base_url>|<client_id>``; the alias is not part of it."""

    def test_a_token_cached_under_the_documented_key_is_picked_up(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        key = f"{_CUSTOM_API}|my-cid"
        FileTokenCache(seed.cache_dir).save(
            key,
            CachedToken(
                access_token="access",
                refresh_token="refresh",
                expires_at=time.time() + 3600,
                issuer=_CUSTOM_AUTH,
                alias="dev",
            ),
        )
        seed.prefs_row(key, None, _CUSTOM_AUTH, "dev")

        used = sbplus("auth", "use", "dev")
        status = sbplus("auth", "status")

        assert used.exit_code == 0, used.output
        assert f"Activated dev (my-cid @ {_CUSTOM_API})" in used.stderr
        assert seed.active() == ActiveCredential(
            base_url=_CUSTOM_API, client_id="my-cid"
        )
        assert "Status: VALID" in status.stdout

    def test_a_login_caches_under_a_key_that_omits_the_alias(
        self, sbplus: Sbplus, seed: Seeder, browser: FakeBrowser
    ) -> None:
        result = _custom_login(sbplus, "y\ndev\n", redirect_uri=browser.redirect_uri)

        assert result.exit_code == 0, result.output
        assert seed.cached_keys() == [f"{_CUSTOM_API}|{CLIENT_ID}"]
        assert seed.stored_prefs()[f"{_CUSTOM_API}|{CLIENT_ID}"]["alias"] == "dev"


class TestAliasValidation:
    """A typed alias is ``[a-z0-9._-]{1,32}`` and never a reserved name."""

    @pytest.mark.parametrize(
        "alias", ["ok-alias.2", "a", "a_b", "a.b", "a-b", "1234", "a" * 32]
    )
    def test_an_allowed_alias_is_stored(
        self, sbplus: Sbplus, seed: Seeder, browser: FakeBrowser, alias: str
    ) -> None:
        result = _custom_login(
            sbplus, f"y\n{alias}\n", redirect_uri=browser.redirect_uri
        )

        assert result.exit_code == 0, result.output
        assert f"Logged in as {alias} ({CLIENT_ID} @ {_CUSTOM_API})" in result.stderr
        assert seed.stored_prefs()[f"{_CUSTOM_API}|{CLIENT_ID}"]["alias"] == alias

    @pytest.mark.parametrize(
        "typed",
        [
            pytest.param("   ", id="blank"),
            pytest.param("My Alias", id="whitespace-and-uppercase"),
            pytest.param("a" * 33, id="over-length"),
            pytest.param("a|b", id="pipe"),
            pytest.param("a/b", id="slash"),
            pytest.param("café", id="non-ascii"),
        ],
    )
    def test_a_malformed_alias_is_refused_before_the_browser_opens(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, typed: str
    ) -> None:
        result = _custom_login(sbplus, _rejected_every_time(typed))

        assert result.exit_code == 1
        assert result.stderr.count(f"Invalid alias: {typed.strip()!r}") == _ATTEMPTS
        assert "Too many invalid alias attempts; aborting." in result.stderr
        assert broker.oauth.token_requests == []
        assert seed.stored_prefs() == {}

    @pytest.mark.parametrize(("env", "other"), [("sand", "prod"), ("prod", "sand")])
    def test_the_other_reserved_name_is_refused_on_a_named_login(
        self, sbplus: Sbplus, seed: Seeder, env: str, other: str
    ) -> None:
        result = _env_login(sbplus, env, _rejected_every_time(other))

        assert result.exit_code == 1
        assert f"Alias {other!r} is reserved" in result.stderr
        assert seed.stored_prefs() == {}


class TestSuggestedAlias:
    """The prompt's default: the environment, else the auth server's hostname."""

    @pytest.mark.parametrize("env", ["sand", "prod"])
    def test_a_named_login_suggests_the_environment(
        self, sbplus: Sbplus, env: str
    ) -> None:
        result = _env_login(sbplus, env, _rejected_every_time("BAD"))

        assert f"Alias [{env}]:" in result.output

    def test_a_custom_login_suggests_the_auth_server_hostname(
        self, sbplus: Sbplus
    ) -> None:
        result = _custom_login(sbplus, _rejected_every_time("BAD"))

        assert f"Alias [{_CUSTOM_HOST}]:" in result.output

    @pytest.mark.parametrize(
        ("taken", "suggested"),
        [
            pytest.param(["prod", "dev"], _CUSTOM_HOST, id="other-names-taken"),
            pytest.param([_CUSTOM_HOST], f"{_CUSTOM_HOST}-2", id="first-collision"),
            pytest.param(
                [_CUSTOM_HOST, f"{_CUSTOM_HOST}-2", f"{_CUSTOM_HOST}-3"],
                f"{_CUSTOM_HOST}-4",
                id="skips-taken-suffixes",
            ),
            pytest.param(
                [_CUSTOM_HOST, f"{_CUSTOM_HOST}-3"],
                f"{_CUSTOM_HOST}-2",
                id="fills-a-gap",
            ),
        ],
    )
    def test_a_taken_suggestion_steps_to_the_next_free_suffix(
        self, sbplus: Sbplus, seed: Seeder, taken: list[str], suggested: str
    ) -> None:
        for index, alias in enumerate(taken):
            _seed_custom_alias(seed, index, alias)

        result = _custom_login(sbplus, _rejected_every_time("BAD"))

        assert f"Alias [{suggested}]:" in result.output

    def test_accepting_the_suggestion_stores_it(
        self, sbplus: Sbplus, seed: Seeder, browser: FakeBrowser
    ) -> None:
        _seed_custom_alias(seed, 0, _CUSTOM_HOST)

        result = _custom_login(sbplus, "y\n\n", redirect_uri=browser.redirect_uri)

        assert result.exit_code == 0, result.output
        stored = seed.stored_prefs()[f"{_CUSTOM_API}|{CLIENT_ID}"]
        assert stored["alias"] == f"{_CUSTOM_HOST}-2"


class TestAliasAlreadyUsed:
    def test_a_typed_alias_another_credential_holds_aborts_before_the_browser(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _seed_custom_alias(seed, 0, "dev")

        result = _custom_login(sbplus, "y\ndev\n")

        assert result.exit_code == 1
        assert (
            "alias 'dev' is already used by another credential"
            " — see 'sbplus auth list'"
        ) in result.flat_stderr
        assert broker.oauth.token_requests == []


class TestLongLabel:
    """``<alias> (<client-id> @ <base-url>)``, deriving an alias when none is stored."""

    def test_a_stored_alias_heads_the_long_label(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.custom_server(
            _CUSTOM_AUTH, base_url=_SAND_URL, client_id="cid-1", alias="dev"
        )

        result = sbplus("auth", "status")

        assert result.exit_code == 0, result.output
        assert f"dev (cid-1 @ {_SAND_URL})" in result.stdout

    @pytest.mark.parametrize(
        ("base_url", "derived"),
        [
            pytest.param(api_base_of("sand"), "sand", id="sand-canonical"),
            pytest.param(api_base_of("prod"), "prod", id="prod-canonical"),
            pytest.param(_CUSTOM_API, "api.example.test", id="hostname"),
        ],
    )
    def test_an_unaliased_credential_is_labelled_from_its_base_url(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        base_url: str,
        derived: str,
    ) -> None:
        cred = seed.without_prefs(base_url)

        result = sbplus("auth", "status")

        assert result.exit_code == 0, result.output
        assert f"{derived} ({CLIENT_ID} @ {cred.base_url})" in result.stdout


class TestShortLabel:
    """``auth list`` shows the alias, or the raw key for a row without prefs."""

    def test_list_shows_aliases_and_marks_the_active_one(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.credential("prod", active=False)
        seed.custom_server(_CUSTOM_AUTH, base_url=_CUSTOM_API)

        result = sbplus("auth", "list")

        assert result.exit_code == 0, result.output
        lines = result.stdout.splitlines()
        assert "  prod" in lines
        assert f"* {_CUSTOM_HOST}" in lines
        assert f"{_PROD_URL}|{CLIENT_ID}" not in result.stdout

    def test_a_row_without_prefs_is_listed_by_its_cache_key(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        cred = seed.without_prefs(_CUSTOM_API, active=False)

        result = sbplus("auth", "list")

        assert result.exit_code == 0, result.output
        assert f"  {cred.key}" in result.stdout.splitlines()


class TestResolveReservedAlias:
    """``sand``/``prod`` resolve by canonical base URL, not by the stored alias."""

    @pytest.mark.parametrize(
        ("env", "base_url"), [("prod", _PROD_URL), ("sand", _SAND_URL)]
    )
    def test_a_reserved_alias_activates_the_canonical_row(
        self, sbplus: Sbplus, seed: Seeder, env: NamedEnv, base_url: str
    ) -> None:
        seed.credential(env, client_id=f"cid-{env}", active=False)

        result = sbplus("auth", "use", env)

        assert result.exit_code == 0, result.output
        assert f"Activated {env} (cid-{env} @ {base_url})" in result.stderr
        assert seed.active() == ActiveCredential(
            base_url=base_url, client_id=f"cid-{env}"
        )

    def test_a_custom_row_aliased_prod_is_not_what_prod_resolves_to(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.custom_server(
            _CUSTOM_AUTH, base_url=_CUSTOM_API, alias="prod", active=False
        )

        result = sbplus("auth", "use", "prod")

        assert result.exit_code == 1
        assert f"Reserved alias 'prod' resolves to {_PROD_URL}" in result.flat_stderr
        assert seed.active() is None


class TestResolveCustomAlias:
    def test_a_custom_alias_activates_its_row(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.custom_server(
            _CUSTOM_AUTH,
            base_url=_CUSTOM_API,
            client_id="my-cid",
            alias="my-fork",
            active=False,
        )

        result = sbplus("auth", "use", "my-fork")

        assert result.exit_code == 0, result.output
        assert f"Activated my-fork (my-cid @ {_CUSTOM_API})" in result.stderr
        assert seed.active() == ActiveCredential(
            base_url=_CUSTOM_API, client_id="my-cid"
        )

    def test_an_unknown_alias_is_named_in_the_error(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.custom_server(_CUSTOM_AUTH, base_url=_CUSTOM_API)

        result = sbplus("auth", "use", "no-such")

        assert result.exit_code == 1
        assert "No credential aliased 'no-such'." in result.flat_stderr

    def test_an_alias_is_unknown_when_nothing_is_stored(self, sbplus: Sbplus) -> None:
        result = sbplus("auth", "status", "anything")

        assert result.exit_code == 1
        assert "No credential aliased 'anything'." in result.flat_stderr

    def test_a_legacy_row_is_matched_only_by_its_migrated_alias(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        cred = seed.without_prefs(_CUSTOM_API)
        seed.prefs_row(cred.key, None, _CUSTOM_AUTH, None)

        result = sbplus("auth", "use", "anything")

        assert result.exit_code == 1
        assert "No credential aliased 'anything'." in result.flat_stderr
        assert f"migrated: {cred.key} → alias 'api.example.test'" in result.stderr

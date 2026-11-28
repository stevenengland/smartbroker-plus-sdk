"""``sbplus auth login`` always-prompt alias flow.

Covers acceptance criteria AC1, AC2, AC3, AC4, AC5 of slice #400: the
prompt default, the uniqueness gate (before the browser opens), the
reserved-on-custom guard, the malformed re-prompt cap, and the
``<alias> (<client-id> @ <base-url>)`` success line. Every test is a real
login against the fake broker; a test that does not request ``browser``
also proves the browser never opened.
"""

from __future__ import annotations

from typing import Optional

import pytest

from smartbroker_plus_sdk import Environment, resolve_environment
from tests._fake_broker import (
    FakeBroker,
)
from tests._fake_browser import (
    FakeBrowser,
)
from tests._seeding import (
    CLIENT_ID,
    CLIENT_SECRET,
    Seeder,
    cache_key,
)
from tests._token_state import (
    EXPIRED,
)
from tests.cli._harness import (
    CliResult,
    Sbplus,
)

_CUSTOM_AUTH_BASE = "https://auth.example.com/realms/x"
_CUSTOM_API_BASE = "https://api.example.com"
_LEGACY_CLIENT_ID = "api-trading"
_SAND_BASE = resolve_environment(Environment.SAND).api_base_url
_PROD_BASE = resolve_environment(Environment.PROD).api_base_url
_CUSTOM_KEY = f"{_CUSTOM_API_BASE}|{CLIENT_ID}"
_SAND_KEY = f"{_SAND_BASE}|{CLIENT_ID}"


def _sand_login(
    sbplus: Sbplus,
    answers: str,
    browser: Optional[FakeBrowser] = None,
    client_id: str = CLIENT_ID,
) -> CliResult:
    """``auth login --env sand``; pass ``browser`` when the run reaches PKCE."""
    redirect = ["--redirect-uri", browser.redirect_uri] if browser else []
    return sbplus(
        *redirect,
        "--client-id",
        client_id,
        "--client-secret",
        CLIENT_SECRET,
        "auth",
        "login",
        "--env",
        "sand",
        input=answers,
    )


def _custom_login(
    sbplus: Sbplus, answers: str, browser: Optional[FakeBrowser] = None
) -> CliResult:
    """A custom-server ``auth login``; pass ``browser`` when it reaches PKCE."""
    redirect = ["--redirect-uri", browser.redirect_uri] if browser else []
    return sbplus(
        *redirect,
        "--base-url",
        _CUSTOM_API_BASE,
        "--client-id",
        CLIENT_ID,
        "--client-secret",
        CLIENT_SECRET,
        "--auth-base-url",
        _CUSTOM_AUTH_BASE,
        "auth",
        "login",
        input=answers,
    )


def _alias_of(seed: Seeder, key: str) -> object:
    return seed.stored_prefs()[key]["alias"]


class TestAliasPromptDefaultSandEnv:
    """AC1 — sand login prompts with default ``sand``; persists alias=sand."""

    def test_default_alias_for_sand_env_persists_sand(
        self, sbplus: Sbplus, seed: Seeder, browser: FakeBrowser
    ) -> None:
        # consent prompt → y; alias prompt → accept default (empty Enter)
        result = _sand_login(sbplus, "y\n\n", browser)

        assert result.exit_code == 0, result.output
        assert _alias_of(seed, _SAND_KEY) == "sand"

    def test_success_message_uses_display_long(
        self, sbplus: Sbplus, browser: FakeBrowser
    ) -> None:
        result = _sand_login(sbplus, "y\n\n", browser)

        assert result.exit_code == 0, result.output
        assert f"Logged in as sand ({CLIENT_ID} @ {_SAND_BASE})" in result.output


class TestAliasPromptDefaultCustom:
    """AC2 — custom-URL login prompts with hostname-derived default."""

    def test_default_alias_is_auth_base_hostname(
        self, sbplus: Sbplus, seed: Seeder, browser: FakeBrowser
    ) -> None:
        result = _custom_login(sbplus, "y\n\n", browser)

        assert result.exit_code == 0, result.output
        assert _alias_of(seed, _CUSTOM_KEY) == "auth.example.com"


class TestReservedAliasOnCustom:
    """AC3 — reserved alias on custom-URL login aborts before PKCE."""

    @pytest.mark.parametrize("reserved", ["sand", "prod"])
    def test_typing_a_reserved_name_on_custom_aborts_with_message(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, reserved: str
    ) -> None:
        result = _custom_login(sbplus, f"y\n{reserved}\n")

        assert result.exit_code == 1
        assert (
            f"'{reserved}' is a reserved alias"
            f" for the canonical {reserved} environment" in result.flat
        )
        assert broker.requests == []
        assert seed.cached_keys() == []


class TestAliasUniquenessGate:
    """AC4 — alias clash with another cached credential aborts before PKCE."""

    def test_clash_with_a_reserved_name_aborts_before_pkce(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.credential("prod", client_id="other-client", active=False)

        # Custom-URL login, user types "prod" — would collide with the seeded alias.
        result = _custom_login(sbplus, "y\nprod\n")

        # Reserved-on-custom triggers first for "prod".
        assert result.exit_code == 1
        assert broker.requests == []
        assert seed.cached_keys() == [f"{_PROD_BASE}|other-client"]

    def test_non_reserved_clash_aborts_with_message_before_pkce(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.custom_server(
            _CUSTOM_AUTH_BASE,
            base_url=_CUSTOM_API_BASE,
            client_id="other-client",
            alias="my-broker",
            active=False,
        )

        result = _custom_login(sbplus, "y\nmy-broker\n")

        assert result.exit_code == 1
        assert (
            "alias 'my-broker' is already used by another credential"
            " — see 'sbplus auth list'" in result.flat
        )
        assert broker.requests == []


class TestMalformedAliasReprompt:
    """AC5 — malformed alias re-prompts up to 3 times then aborts exit 1."""

    def test_three_malformed_then_abort(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        # Three malformed entries (uppercase, contains pipe, has whitespace).
        result = _custom_login(sbplus, "y\nBadCase\na|b\nhas space\n")

        assert result.exit_code == 1
        assert result.output.count("Alias") == 3
        assert broker.requests == []
        assert seed.cached_keys() == []
        assert seed.active() is None
        assert seed.stored_prefs() == {}


_LEGACY_SAND_KEY = cache_key(_SAND_BASE, _LEGACY_CLIENT_ID)


class TestLoginWithUnmigratedCredentialForSameEnvironment:
    """Adding a credential when a legacy row already holds the derived alias.

    Regression for #494. Migration used to run at the alias prompt, after
    the environment-singleton guard had already passed on an unmigrated
    view — so the legacy row silently claimed the very alias the new
    credential had just defaulted to, and the flow rejected itself.
    """

    def test_prefs_only_legacy_row_reaches_the_singleton_guard(
        self, sbplus: Sbplus, seed: Seeder, browser: FakeBrowser
    ) -> None:
        """A legacy row with no cached token is still an existing credential."""
        seed.prefs_row(_LEGACY_SAND_KEY, "sand", None, None)

        # replace prompt → y; persistence consent → y; alias → default
        result = _sand_login(sbplus, "y\ny\n\n", browser)

        assert result.exit_code == 0, result.output
        assert "already used by another credential" not in result.output
        prefs = seed.stored_prefs()
        assert _LEGACY_SAND_KEY not in prefs
        assert prefs[_SAND_KEY]["alias"] == "sand"

    def test_guard_names_the_legacy_row_by_its_migrated_alias(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        """Migration is observable to the guard, not merely before the prompt.

        The replace prompt renders the credential it found. Naming it
        ``sand`` proves the row was already migrated when the guard read
        it — an unmigrated row has no alias to render.
        """
        seed.prefs_row(_LEGACY_SAND_KEY, "sand", None, None)

        result = _sand_login(sbplus, "n\n")  # decline the replace prompt

        assert result.exit_code == 1
        assert f"sand ({_LEGACY_CLIENT_ID} @ {_SAND_BASE})" in result.flat
        assert broker.requests == []


class TestDefaultAliasStepsAsideForAnAlreadyTakenName:
    """The suggested default never collides with a name already in use.

    A legacy custom-URL row sharing the canonical base URL migrates to
    the very alias a named-environment login defaults to. The two
    credentials are both legitimate — no environment-singleton conflict
    holds them apart — so the incoming one is offered the next free name
    instead of being rejected for a name it never chose.
    """

    def test_default_steps_to_next_free_name(
        self, sbplus: Sbplus, seed: Seeder, browser: FakeBrowser
    ) -> None:
        legacy = seed.without_prefs(
            _SAND_BASE, client_id=_LEGACY_CLIENT_ID, active=False
        )
        seed.prefs_row(legacy.key, None, _CUSTOM_AUTH_BASE, None)

        # persistence consent → y; alias → accept the suggested default
        result = _sand_login(sbplus, "y\n\n", browser)

        assert result.exit_code == 0, result.output
        assert "already used by another credential" not in result.output
        assert _alias_of(seed, legacy.key) == "sand"
        assert _alias_of(seed, _SAND_KEY) == "sand-2"


_DERIVED_DEFAULT_ALIAS = "auth.example.com"


class TestTypedAliasCollisionStillRejected:
    """Stepping the default aside does not soften the uniqueness gate.

    Only the *suggested* name steps aside. A name the user types is
    still measured against every configured alias, including the one the
    suggestion just vacated.
    """

    def _seed_taken(self, seed: Seeder) -> None:
        seed.custom_server(
            _CUSTOM_AUTH_BASE,
            base_url=_CUSTOM_API_BASE,
            client_id="other-client",
            alias=_DERIVED_DEFAULT_ALIAS,
            active=False,
        )

    def test_typing_the_vacated_name_is_rejected(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        self._seed_taken(seed)

        # persistence consent → y; then type the already-taken name
        result = _custom_login(sbplus, f"y\n{_DERIVED_DEFAULT_ALIAS}\n")

        assert result.exit_code == 1
        assert "already used by another credential" in result.output
        assert broker.requests == []

    def test_suggested_default_for_that_same_login_is_free(
        self, sbplus: Sbplus, seed: Seeder, browser: FakeBrowser
    ) -> None:
        self._seed_taken(seed)

        result = _custom_login(sbplus, "y\n\n", browser)

        assert result.exit_code == 0, result.output
        assert _alias_of(seed, _CUSTOM_KEY) == "auth.example.com-2"


_LOGGED_IN_AS_SAND = f"Logged in as sand ({CLIENT_ID} @ {_SAND_BASE})"


class TestActivateOrPkceCanonicalSuccessLine:
    """Re-use paths of an existing credential announce ``display_long``.

    Closes the snapshot-coverage gap called out in PRD #397 capstone F10:
    each way an existing sand credential is re-activated — a valid cached
    token, a successful refresh, a PKCE fallback — prints the canonical
    ``<alias> (<client-id> @ <base-url>)`` shape.
    """

    def test_cached_valid_token_branch_uses_display_long(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.credential("sand", active=False)

        result = _sand_login(sbplus, "\n")

        assert result.exit_code == 0, result.output
        assert _LOGGED_IN_AS_SAND in result.output
        assert broker.requests == []

    def test_refresh_success_branch_uses_display_long(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        cred = seed.credential("sand", token=EXPIRED, active=False)

        result = _sand_login(sbplus, "\n")

        assert result.exit_code == 0, result.output
        assert _LOGGED_IN_AS_SAND in result.output
        assert [form["grant_type"] for form in broker.oauth.forms()] == [
            "refresh_token"
        ]
        stored = seed.token(cred)
        assert stored is not None
        assert stored.access_token == broker.oauth.latest.access_token

    def test_pkce_fallback_branch_uses_display_long(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        browser: FakeBrowser,
    ) -> None:
        seed.credential("sand", token=EXPIRED, active=False)
        broker.oauth.reject_refresh()

        result = _sand_login(sbplus, "\n", browser)

        assert result.exit_code == 0, result.output
        assert _LOGGED_IN_AS_SAND in result.output
        assert [form["grant_type"] for form in broker.oauth.forms()] == [
            "refresh_token",
            "authorization_code",
        ]


class TestReplaceCredentialsPromptRendersCanonicalLabel:
    """Anti-regression for F3: the env-singleton replace prompt names the
    existing entry via ``display_long``, not an ad-hoc ``client_id:`` string.
    """

    def test_replace_prompt_contains_canonical_form_then_aborts_on_no(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.credential("sand")

        result = _sand_login(sbplus, "N\n", client_id="different-client")

        # A different client id under env=sand triggers the replace prompt,
        # which renders the existing entry's canonical label.
        assert f"sand ({CLIENT_ID} @ {_SAND_BASE})" in result.flat
        assert "client_id:" not in result.output
        assert result.exit_code == 1
        assert broker.requests == []

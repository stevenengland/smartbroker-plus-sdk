"""``sbplus auth use <alias>`` alias-based selector flow.

Covers acceptance criteria AC1-AC5 of slice old#401: the format check before
the lookup, the reserved and custom happy paths, and the typed error
messages.
"""

from __future__ import annotations

from smartbroker_plus_sdk import ActiveCredential
from tests._seeding import (
    Seeder,
)
from tests.cli._harness import (
    Sbplus,
)

_CLIENT_ID = "test-client"
_SAND_URL = "https://api.sand.paas.winning.wocio.de"
_PROD_URL = "https://api.smartbrokerplus.de"
_CUSTOM_API = "https://api.example.com"
_CUSTOM_AUTH = "https://auth.example.com/realms/x"


class TestAuthUseReservedHappyPath:
    """AC1 — ``sbplus auth use prod`` activates the prod row, prints the long label."""

    def test_activates_prod_and_prints_canonical_line(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.credential("prod", active=False)

        result = sbplus("auth", "use", "prod")

        assert result.exit_code == 0, result.output
        assert f"Activated prod ({_CLIENT_ID} @ {_PROD_URL})" in result.stderr
        assert seed.active() == ActiveCredential(
            base_url=_PROD_URL, client_id=_CLIENT_ID
        )


class TestAuthUseCustomAliasHappyPath:
    """AC2 — ``sbplus auth use my-fork`` activates the matching custom row."""

    def test_activates_custom_and_prints_canonical_line(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.custom_server(
            _CUSTOM_AUTH, base_url=_CUSTOM_API, alias="my-fork", active=False
        )

        result = sbplus("auth", "use", "my-fork")

        assert result.exit_code == 0, result.output
        assert f"Activated my-fork ({_CLIENT_ID} @ {_CUSTOM_API})" in result.stderr
        assert seed.active() == ActiveCredential(
            base_url=_CUSTOM_API, client_id=_CLIENT_ID
        )


class TestAuthUseRawKeyRejection:
    """AC3 — selector containing ``|`` is rejected before any store lookup."""

    def test_pipe_selector_exits_1_with_raw_key_message(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.credential("prod", active=False)

        result = sbplus("auth", "use", "https://x|client")

        assert result.exit_code == 1
        expected = (
            "'https://x|client' looks like a raw cache key; "
            "auth use accepts a credential alias — see 'sbplus auth list'"
        )
        assert expected in result.flat_stderr

    def test_active_pointer_unchanged_on_raw_key(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.credential("prod", active=False)

        sbplus("auth", "use", "https://x|client")

        assert seed.active() is None

    def test_format_check_runs_before_prefs_load(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        """Raw key rejection happens without touching the prefs store.

        If the format check ran *after* the lookup, a malformed selector
        that happens not to exist in the prefs store would surface as
        "unknown alias" — the old error-order bug. The verbatim message
        carries the raw-key wording, never the unknown-alias wording.
        """
        seed.credential("prod", active=False)

        result = sbplus("auth", "use", "foo|bar")

        assert result.exit_code == 1
        assert "looks like a raw cache key" in result.output
        assert "No credential aliased" not in result.output


class TestAuthUseUnknownAlias:
    """AC4 — unknown alias prints the typed error and exits 1."""

    def test_unknown_alias_message_and_exit_1(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.credential("prod", active=False)

        result = sbplus("auth", "use", "no-such-alias")

        assert result.exit_code == 1
        expected = (
            "No credential aliased 'no-such-alias'. "
            "Run 'sbplus auth list' to see available aliases."
        )
        assert expected in result.flat_stderr
        assert seed.active() is None


class TestAuthUseReservedWithoutCache:
    """AC5 — reserved alias with no matching cached row reports canonical URL."""

    def test_sand_without_cache_message_and_exit_1(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.credential("prod", active=False)

        result = sbplus("auth", "use", "sand")

        assert result.exit_code == 1
        expected = (
            f"Reserved alias 'sand' resolves to {_SAND_URL} "
            "but no matching credential is cached. "
            "Run 'sbplus auth login --env sand' first."
        )
        assert expected in result.flat_stderr
        assert seed.active() is None


class TestAuthUseHelp:
    """AC7 (structural) — help text reads ``<alias>`` not ``account key``."""

    def test_help_mentions_alias_not_account_key(self, sbplus: Sbplus) -> None:
        result = sbplus("auth", "use", "--help")

        assert result.exit_code == 0
        assert "alias" in result.output.lower()
        assert "account key" not in result.output.lower()

"""``sbplus auth logout [<alias>]`` positional selector + ``--all`` mutex.

Drives the CLI end-to-end: the default farewell in the long label,
positional alias logout, positional-vs-active pointer semantics, ``--all``
full wipe (cache + prefs + active), the mutex against ``--all``, and the
raw-key + unknown-alias error wording shared with ``auth use`` (old#401). The
fake authorization server answers the server-side revoke each logout sends;
where it goes is pinned in ``test_cli_logout_revoke.py``.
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
_PROD_CLIENT = "prod-client"
_SAND_URL = "https://api.sand.paas.winning.wocio.de"
_PROD_URL = "https://api.smartbrokerplus.de"


class TestAuthLogoutActiveDefault:
    """Default farewell uses the long label and clears the active pointer."""

    def test_default_logs_out_active_via_display_long(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        prod = seed.credential("prod")

        result = sbplus("auth", "logout")

        assert result.exit_code == 0, result.output
        assert f"Logged out prod ({_CLIENT_ID} @ {_PROD_URL})" in result.stderr
        assert seed.token(prod) is None
        assert seed.active() is None


class TestAuthLogoutPositionalNonActive:
    """Positional alias logs out the named credential; active pointer untouched."""

    def test_positional_non_active_keeps_active(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        prod = seed.credential("prod", client_id=_PROD_CLIENT, active=False)
        sand = seed.credential("sand")

        result = sbplus("auth", "logout", "prod")

        assert result.exit_code == 0, result.output
        assert f"Logged out prod ({_PROD_CLIENT} @ {_PROD_URL})" in result.stderr
        assert seed.token(prod) is None
        assert seed.token(sand) is not None
        assert seed.active() == ActiveCredential(
            base_url=_SAND_URL, client_id=_CLIENT_ID
        )


class TestAuthLogoutPositionalActive:
    """Positional alias matching the active credential clears the active pointer."""

    def test_positional_matching_active_clears_active(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        sand = seed.credential("sand", active=False)
        prod = seed.credential("prod", client_id=_PROD_CLIENT)

        result = sbplus("auth", "logout", "prod")

        assert result.exit_code == 0, result.output
        assert seed.token(prod) is None
        assert seed.token(sand) is not None
        assert seed.active() is None


class TestAuthLogoutAll:
    """``--all`` wipes every cache row, every prefs row, and the active pointer."""

    def test_all_wipes_cache_prefs_active(self, sbplus: Sbplus, seed: Seeder) -> None:
        seed.credential("sand", active=False)
        seed.credential("prod")

        result = sbplus("auth", "logout", "--all")

        assert result.exit_code == 0, result.output
        assert seed.cached_keys() == []
        assert seed.stored_prefs() == {}
        assert seed.active() is None


class TestAuthLogoutMutex:
    """Positional + ``--all`` together → usage error, exit 2."""

    def test_positional_and_all_are_mutually_exclusive(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        prod = seed.credential("prod")

        result = sbplus("auth", "logout", "prod", "--all")

        assert result.exit_code == 2
        combined = result.flat
        assert "mutually exclusive" in combined
        assert "--all" in combined
        assert seed.token(prod) is not None


class TestAuthLogoutUnknownAlias:
    """Unknown alias prints the typed error and exits 1."""

    def test_unknown_alias_message_and_exit_1(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.credential("prod")

        result = sbplus("auth", "logout", "no-such-alias")

        assert result.exit_code == 1
        expected = (
            "No credential aliased 'no-such-alias'. "
            "Run 'sbplus auth list' to see available aliases."
        )
        assert expected in result.flat_stderr


class TestAuthLogoutRawKeyRejection:
    """Selector containing ``|`` is rejected with the raw-key message."""

    def test_pipe_selector_exits_1_with_raw_key_message(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.credential("prod")

        result = sbplus("auth", "logout", "https://x|client")

        assert result.exit_code == 1
        assert "'https://x|client' looks like a raw cache key" in result.flat_stderr

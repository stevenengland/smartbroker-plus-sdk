"""``sbplus auth status [<alias>]`` selector + pinned output shape.

Covers acceptance criteria of slice #403: the block view headed by the long
label, ``--all`` table cells holding the short label, a positional alias for
read-only inspection of a non-active credential, the mutex against
``--all``, the raw-key and unknown-alias wording shared with ``auth use``
(#401), and the unchanged empty-state path.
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
_CUSTOM_API = "https://api.example.com"
_CUSTOM_AUTH = "https://auth.example.com/realms/x"


class TestAuthStatusActiveBlockView:
    """Active block view headed by the long label."""

    def test_header_uses_display_long_with_status_lines(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.credential("prod")

        result = sbplus("auth", "status")

        assert result.exit_code == 0, result.output
        assert f"prod ({_CLIENT_ID} @ {_PROD_URL})" in result.stdout
        assert "Status:" in result.stdout
        assert "Expires:" in result.stdout
        assert "Refresh token:" in result.stdout


class TestAuthStatusEmptyState:
    """No active credential preserves today's NOT_LOGGED_IN line."""

    def test_no_active_prints_not_logged_in(self, sbplus: Sbplus) -> None:
        result = sbplus("auth", "status")

        assert result.exit_code == 0
        assert "NOT_LOGGED_IN" in result.output


class TestAuthStatusPositionalAlias:
    """Positional alias renders the named credential's block view, no active mutation."""

    def test_positional_prints_block_for_named_credential(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.credential("prod", client_id=_PROD_CLIENT, active=False)
        seed.credential("sand")

        result = sbplus("auth", "status", "prod")

        assert result.exit_code == 0, result.output
        assert f"prod ({_PROD_CLIENT} @ {_PROD_URL})" in result.stdout
        assert "Status:" in result.stdout

    def test_positional_does_not_change_active_pointer(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.credential("prod", client_id=_PROD_CLIENT, active=False)
        seed.credential("sand")

        sbplus("auth", "status", "prod")

        assert seed.active() == ActiveCredential(
            base_url=_SAND_URL, client_id=_CLIENT_ID
        )


class TestAuthStatusAllTable:
    """``--all`` renders a ``Credential`` column of short labels."""

    def test_table_header_is_credential_and_cells_use_display_label(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.credential("prod", active=False)
        seed.custom_server(
            _CUSTOM_AUTH, base_url=_CUSTOM_API, alias="my-fork", active=False
        )

        result = sbplus("auth", "status", "--all")

        assert result.exit_code == 0, result.output
        assert "Credential" in result.stdout
        assert "prod" in result.stdout
        assert "my-fork" in result.stdout
        assert f"{_PROD_URL}|{_CLIENT_ID}" not in result.stdout
        assert f"{_CUSTOM_API}|{_CLIENT_ID}" not in result.stdout


class TestAuthStatusMutex:
    """Positional + ``--all`` together → usage error, exit 2."""

    def test_positional_and_all_are_mutually_exclusive(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.credential("prod")

        result = sbplus("auth", "status", "prod", "--all")

        assert result.exit_code == 2
        combined = result.flat
        assert "mutually exclusive" in combined
        assert "--all" in combined


class TestAuthStatusUnknownAlias:
    """Unknown alias prints the typed error and exits 1."""

    def test_unknown_alias_message_and_exit_1(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.credential("prod")

        result = sbplus("auth", "status", "no-such-alias")

        assert result.exit_code == 1
        expected = (
            "No credential aliased 'no-such-alias'. "
            "Run 'sbplus auth list' to see available aliases."
        )
        assert expected in result.flat_stderr


class TestAuthStatusRawKeyRejection:
    """Selector containing ``|`` is rejected with the raw-key message."""

    def test_pipe_selector_exits_1_with_raw_key_message(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.credential("prod")

        result = sbplus("auth", "status", "https://x|client")

        assert result.exit_code == 1
        assert "'https://x|client' looks like a raw cache key" in result.flat_stderr

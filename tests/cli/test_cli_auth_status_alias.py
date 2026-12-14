"""``sbplus auth status [<alias>]`` selector + pinned output shape.

Covers acceptance criteria of slice old#403: the block view headed by the long
label, ``--all`` table cells holding the short label, a positional alias for
read-only inspection of a non-active credential, the mutex against
``--all``, the raw-key and unknown-alias wording shared with ``auth use``
(old#401), and the unchanged empty-state path.
"""

from __future__ import annotations

import pytest

from smartbroker_plus_sdk import ActiveCredential
from tests._seeding import (
    Seeder,
)
from tests.cli._harness import (
    Sbplus,
)
from tests.cli._selector_conflict import (
    PROD_AUTH_BASE,
    SAND_AUTH_BASE,
    cache_files,
    selector_conflict,
)

_CLIENT_ID = "test-client"
_PROD_CLIENT = "prod-client"
_SAND_URL = "https://api.sand.paas.winning.wocio.de"
_PROD_URL = "https://api.smartbrokerplus.de"
_CUSTOM_API = "https://api.example.com"
_CUSTOM_AUTH = "https://auth.example.com/realms/x"
_PROD_LABEL = f"prod ({_PROD_CLIENT} @ {_PROD_URL})"
_SAND_SELECTORS = [
    (("--env", "sand"), {}),
    ((), {"SMARTBROKER_ENV": "sand"}),
    ((), {"SMARTBROKER_AUTH_BASE_URL": SAND_AUTH_BASE}),
    (("--env", "prod", "--auth-base-url", SAND_AUTH_BASE), {}),
]
_SAND_SELECTOR_IDS = [
    "env-flag",
    "env-variable",
    "auth-base-url-variable",
    "auth-base-url-wins-over-env",
]
_PROD_SELECTORS = [
    (("--env", "prod"), {}),
    (("--auth-base-url", PROD_AUTH_BASE), {}),
    ((), {"SMARTBROKER_ENV": "sand", "SMARTBROKER_AUTH_BASE_URL": PROD_AUTH_BASE}),
]
_PROD_SELECTOR_IDS = ["env", "auth-base-url", "auth-base-url-wins-over-env"]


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


class TestAuthStatusSelectorConflict:
    """One credential's state is never reported under another server's selector."""

    @pytest.mark.parametrize("argv", [(), ("prod",)], ids=["active", "alias"])
    @pytest.mark.parametrize(
        ("options", "env"), _SAND_SELECTORS, ids=_SAND_SELECTOR_IDS
    )
    def test_a_selector_naming_another_server_is_refused(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        argv: tuple[str, ...],
        options: tuple[str, ...],
        env: dict[str, str],
    ) -> None:
        seed.credential("prod", client_id=_PROD_CLIENT)
        before = cache_files(seed)

        result = sbplus(*options, "auth", "status", *argv, env=env)

        assert result.exit_code == 2, result.output
        expected = selector_conflict(_PROD_LABEL, PROD_AUTH_BASE, SAND_AUTH_BASE)
        assert expected in result.flat_stderr
        assert "Status:" not in result.output
        assert cache_files(seed) == before

    @pytest.mark.parametrize("argv", [(), ("prod",)], ids=["active", "alias"])
    @pytest.mark.parametrize(
        ("options", "env"), _PROD_SELECTORS, ids=_PROD_SELECTOR_IDS
    )
    def test_a_selector_naming_the_own_server_shows_the_block_view(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        argv: tuple[str, ...],
        options: tuple[str, ...],
        env: dict[str, str],
    ) -> None:
        seed.credential("prod", client_id=_PROD_CLIENT)

        result = sbplus(*options, "auth", "status", *argv, env=env)

        assert result.exit_code == 0, result.output
        assert _PROD_LABEL in result.stdout
        assert "Status:" in result.stdout

    def test_a_credential_without_a_stored_server_is_shown(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.without_prefs(_PROD_URL, client_id=_PROD_CLIENT)

        result = sbplus("--env", "sand", "auth", "status")

        assert result.exit_code == 0, result.output
        assert "Status:" in result.stdout

    def test_no_active_credential_is_not_logged_in_under_a_selector(
        self, sbplus: Sbplus
    ) -> None:
        result = sbplus("--env", "sand", "auth", "status")

        assert result.exit_code == 0, result.output
        assert "NOT_LOGGED_IN" in result.output


class TestSelectorsDoNotGateListingOrSwitching:
    """Listing every credential or moving the active pointer refuses no selector."""

    @pytest.mark.parametrize(
        ("options", "env"), _SAND_SELECTORS, ids=_SAND_SELECTOR_IDS
    )
    def test_status_all_lists_every_credential(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        options: tuple[str, ...],
        env: dict[str, str],
    ) -> None:
        seed.credential("prod", client_id=_PROD_CLIENT)
        seed.custom_server(
            _CUSTOM_AUTH, base_url=_CUSTOM_API, alias="my-fork", active=False
        )

        result = sbplus(*options, "auth", "status", "--all", env=env)

        assert result.exit_code == 0, result.output
        assert "prod" in result.stdout
        assert "my-fork" in result.stdout

    def test_list_shows_every_credential(self, sbplus: Sbplus, seed: Seeder) -> None:
        seed.credential("prod", client_id=_PROD_CLIENT)
        seed.credential("sand", active=False)

        result = sbplus("--env", "sand", "auth", "list")

        assert result.exit_code == 0, result.output
        assert "* prod" in result.stdout
        assert "sand" in result.stdout

    def test_use_moves_the_active_pointer(self, sbplus: Sbplus, seed: Seeder) -> None:
        seed.credential("prod", client_id=_PROD_CLIENT, active=False)
        seed.credential("sand")

        result = sbplus("--env", "sand", "auth", "use", "prod")

        assert result.exit_code == 0, result.output
        assert seed.active() == ActiveCredential(
            base_url=_PROD_URL, client_id=_PROD_CLIENT
        )

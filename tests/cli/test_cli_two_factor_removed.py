"""The CLI carries one authentication model: the login session.

``sbplus auth 2fa`` and the ``--2fa-token`` option are gone outright, so
Typer rejects them as it rejects any unknown spelling. Order commands build
their client without a second-factor source, and exit code 6 is retired.
"""

# Exercises internal source paths; retains internal imports per public-surface exception rule (see issue #45).

import inspect
from typing import Any

import pytest

import smartbroker_plus_sdk._cli._client_factory as client_factory_mod
from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk._cli._error_handler import _EXIT_CODES

_USAGE_ERROR = 2
_RETIRED_EXIT_CODE = 6

_TWO_FACTOR_COMMANDS = (
    ["auth", "2fa"],
    ["auth", "2fa", "create"],
    ["auth", "2fa", "create", "--wait"],
    ["auth", "2fa", "status"],
    ["auth", "2fa", "refresh"],
)

_GUARDED_COMMANDS = (
    ["orders", "place", "--order-data-file", "-", "--yes"],
    ["orders", "cancel", "ORD0001"],
    ["orders", "modification", "modify", "ORD0001", "--order-data-file", "-"],
    ["orders", "realtime", "place", "--order-data-file", "-", "--yes"],
)


class TestRemovedSpellings:
    """The removed commands and option fail as usage errors."""

    @pytest.mark.parametrize("argv", _TWO_FACTOR_COMMANDS, ids=" ".join)
    def test_auth_2fa_is_a_usage_error(self, runner: Any, argv: list[str]) -> None:
        result = runner.invoke(app, argv)

        assert result.exit_code == _USAGE_ERROR

    @pytest.mark.parametrize("argv", _GUARDED_COMMANDS, ids=" ".join)
    def test_2fa_token_option_is_a_usage_error(
        self, runner: Any, argv: list[str]
    ) -> None:
        result = runner.invoke(
            app, [*argv, "--portfolio", "P1", "--2fa-token", "tok-1"]
        )

        assert result.exit_code == _USAGE_ERROR
        assert "--2fa-token" in result.output


class TestMakeClientInstallsNoSecondFactor:
    """Client construction has no second-factor branch to take."""

    def test_make_client_takes_only_the_cli_context(self) -> None:
        parameters = inspect.signature(client_factory_mod.make_client).parameters

        assert list(parameters) == ["ctx"]


class TestExitCodeSixIsRetired:
    """No error maps to exit code 6."""

    def test_no_exception_maps_to_the_retired_code(self) -> None:
        assert _RETIRED_EXIT_CODE not in _EXIT_CODES.values()

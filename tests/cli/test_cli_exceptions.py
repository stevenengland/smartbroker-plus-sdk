"""The CLI's own configuration error stays off the public surface.

How it renders and which exit code it maps to is pinned through real
commands in ``test_cli_configuration_error_panel.py``.
"""

from __future__ import annotations

import smartbroker_plus_sdk
import smartbroker_plus_sdk.exceptions as public_exceptions

_CLI_ONLY = "CliConfigurationError"


class TestCliConfigurationError:
    def test_not_re_exported_from_top_level(self) -> None:
        assert not hasattr(smartbroker_plus_sdk, _CLI_ONLY)
        assert _CLI_ONLY not in smartbroker_plus_sdk.__all__

    def test_not_re_exported_from_public_exceptions(self) -> None:
        assert not hasattr(public_exceptions, _CLI_ONLY)
        assert _CLI_ONLY not in public_exceptions.__all__

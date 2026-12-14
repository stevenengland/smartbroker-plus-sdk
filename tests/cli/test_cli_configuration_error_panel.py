"""End-to-end tests for the configuration-vs-parse-error panel split.

Covers the two behavior ACs of old#437:

* AC1: With an active credential that has no stored authorization
  server (no persisted preference), running a command renders the
  ``Configuration Error`` Rich panel and exits 2.
  No ``Usage:`` block precedes the error.
* AC2: With ``--env=garbage``, the parse-time callback still raises
  ``typer.BadParameter`` so Click's standard ``Invalid value for
  '--env'`` panel is rendered and the exit code remains 2.
"""

from __future__ import annotations

from tests._fake_broker import (
    FakeBroker,
)
from tests._seeding import (
    Seeder,
)
from tests.cli._harness import (
    CliResult,
    Sbplus,
)

_LIST_ORDERS = ("orders", "list", "--portfolio", "1234567")


def _without_env(sbplus: Sbplus, seed: Seeder) -> CliResult:
    """Run a command for an active credential with NO env preference persisted."""
    seed.without_prefs("http://api.example.com")
    return sbplus(*_LIST_ORDERS)


class TestConfigurationErrorPanel:
    """AC1: missing-config renders the Configuration Error Rich panel."""

    def test_missing_env_renders_configuration_error_panel(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        result = _without_env(sbplus, seed)

        assert result.exit_code == 2
        assert "Configuration Error" in result.output
        assert "No authorization server is stored for this credential" in (
            result.output
        )
        assert (
            "Log in to it again with 'sbplus --base-url http://api.example.com"
            " --client-id test-client auth login'" in result.flat
        )
        assert broker.requests == []

    def test_missing_env_has_no_usage_block(self, sbplus: Sbplus, seed: Seeder) -> None:
        result = _without_env(sbplus, seed)

        assert "Usage:" not in result.output


class TestParseErrorPanel:
    """AC2: --env=garbage still surfaces Click's BadParameter panel."""

    def test_garbage_env_renders_click_bad_parameter_panel(
        self, sbplus: Sbplus
    ) -> None:
        result = sbplus("--env", "garbage", *_LIST_ORDERS)

        assert result.exit_code == 2
        assert "Invalid value for '--env'" in result.output
        assert "'garbage' is not a valid environment" in result.output
        assert "Configuration Error" not in result.output

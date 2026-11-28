"""``sbplus --version``."""

import platform
from importlib import metadata

from mockito import when

from tests.cli._harness import (
    Sbplus,
)

_DISTRIBUTION = "smartbroker-plus-sdk"
_VERSION = "--version"


class TestVersionOption:
    def test_first_line_is_the_installed_distribution_version(
        self, sbplus: Sbplus
    ) -> None:
        # when
        result = sbplus(_VERSION)

        # then
        assert result.exit_code == 0
        assert result.stdout.splitlines()[0] == (
            f"sbplus {metadata.version(_DISTRIBUTION)}"
        )

    def test_second_line_names_the_python_runtime_and_platform(
        self, sbplus: Sbplus
    ) -> None:
        # when
        result = sbplus(_VERSION)

        # then
        assert result.stdout.splitlines()[1:] == [
            f"Python {platform.python_version()}"
            f" ({platform.python_implementation()}) on {platform.platform()}"
        ]
        assert result.stderr == ""

    def test_reports_unknown_when_distribution_metadata_is_missing(
        self, sbplus: Sbplus
    ) -> None:
        # given
        when(metadata).version(_DISTRIBUTION).thenRaise(
            metadata.PackageNotFoundError(_DISTRIBUTION)
        )

        # when
        result = sbplus(_VERSION)

        # then
        assert result.exit_code == 0
        assert result.stdout.splitlines()[0] == "sbplus unknown"

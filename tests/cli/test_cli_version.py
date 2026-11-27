"""``sbplus --version`` and the ``python -m smartbroker_plus_sdk`` entry point."""

import platform
from importlib import metadata
from typing import Any

from mockito import verify, when

from smartbroker_plus_sdk._cli import _entrypoint
from smartbroker_plus_sdk._cli._app import app
from tests.cli import _doc_sources  # private-import-allow: test-suite-internal helper

_DISTRIBUTION = "smartbroker-plus-sdk"


class TestVersionOption:
    def test_first_line_is_the_installed_distribution_version(
        self, runner: Any
    ) -> None:
        # when
        result = runner.invoke(app, ["--version"])

        # then
        assert result.exit_code == 0
        assert result.output.splitlines()[0] == (
            f"sbplus {metadata.version(_DISTRIBUTION)}"
        )

    def test_second_line_names_the_python_runtime_and_platform(
        self, runner: Any
    ) -> None:
        # when
        result = runner.invoke(app, ["--version"])

        # then
        assert result.output.splitlines()[1:] == [
            f"Python {platform.python_version()}"
            f" ({platform.python_implementation()}) on {platform.platform()}"
        ]

    def test_reports_unknown_when_distribution_metadata_is_missing(
        self, runner: Any
    ) -> None:
        # given
        when(metadata).version(_DISTRIBUTION).thenRaise(
            metadata.PackageNotFoundError(_DISTRIBUTION)
        )

        # when
        result = runner.invoke(app, ["--version"])

        # then
        assert result.exit_code == 0
        assert result.output.splitlines()[0] == "sbplus unknown"


def test_a_documented_version_invocation_parses() -> None:
    # The documentation contract only parses, but click runs an eager
    # option's callback during parsing, and --version finishes the run there.
    _doc_sources.parse(["--version"])


def test_module_entry_delegates_to_the_console_script_entrypoint() -> None:
    # given
    when(_entrypoint).main().thenReturn(None)
    import smartbroker_plus_sdk.__main__ as module_entry

    # when
    module_entry.main()

    # then
    verify(_entrypoint, times=1).main()

"""Each built artifact installs and runs as a clean consumer receives it."""

from pathlib import Path

import pytest

from tests.artifacts._installed_artifact import (  # private-import-allow: test-suite-internal helper
    ARTIFACT_KINDS,
    EXTRAS,
    INSTALL_HINT,
)

# Creating a venv and installing from an index dwarfs the suite's 5 s default.
pytestmark = pytest.mark.timeout(900)


@pytest.mark.parametrize("extra", EXTRAS)
@pytest.mark.parametrize("kind", ARTIFACT_KINDS)
def test_the_installed_version_is_the_artifact_version(
    artifact_environment, kind, extra
):
    # given
    installed = artifact_environment(kind, extra)

    # when
    report = installed.probe()

    # then
    assert report["version"] == installed.version


@pytest.mark.parametrize("extra", EXTRAS)
@pytest.mark.parametrize("kind", ARTIFACT_KINDS)
def test_the_sdk_is_imported_from_the_clean_environment(
    artifact_environment, kind, extra
):
    # given
    installed = artifact_environment(kind, extra)

    # when
    package_file = Path(str(installed.probe()["package_file"])).resolve()

    # then
    assert installed.venv.resolve() in package_file.parents


@pytest.mark.parametrize("extra", EXTRAS)
@pytest.mark.parametrize("kind", ARTIFACT_KINDS)
def test_every_public_namespace_imports(artifact_environment, kind, extra):
    # given
    installed = artifact_environment(kind, extra)

    # when
    imported = installed.probe()["imported"]

    # then
    assert imported == [
        "smartbroker_plus_sdk",
        "smartbroker_plus_sdk.trading",
        "smartbroker_plus_sdk.market",
        "smartbroker_plus_sdk.account",
        "smartbroker_plus_sdk.exceptions",
    ]


@pytest.mark.parametrize("kind", ARTIFACT_KINDS)
def test_an_sdk_only_install_carries_no_cli_dependencies(artifact_environment, kind):
    # given
    installed = artifact_environment(kind, "sdk")

    # when
    missing = installed.probe()["missing_cli_modules"]

    # then
    assert missing == ["typer", "rich"]


@pytest.mark.parametrize("kind", ARTIFACT_KINDS)
def test_sdk_only_entry_points_explain_how_to_add_the_cli(artifact_environment, kind):
    # given
    installed = artifact_environment(kind, "sdk")

    # when
    console = installed.run_console_script("sbplus")
    module = installed.run_module("smartbroker_plus_sdk")

    # then
    for result in (console, module):
        assert result.returncode == 1
        assert INSTALL_HINT in result.stderr


@pytest.mark.parametrize("kind", ARTIFACT_KINDS)
def test_cli_entry_points_report_the_installed_version(artifact_environment, kind):
    # given
    installed = artifact_environment(kind, "cli")

    # when
    console = installed.run_console_script("sbplus", "--version")
    module = installed.run_module("smartbroker_plus_sdk", "--version")

    # then
    for result in (console, module):
        assert result.returncode == 0, result.stderr
        assert result.stdout.splitlines()[0] == f"sbplus {installed.version}"

"""Installs into a smoke-test venv cannot be redirected by the caller's pip settings."""

import pytest

from tests.artifacts._installed_artifact import (  # private-import-allow: test-suite-internal helper
    scrubbed_environment,
)


@pytest.mark.parametrize(
    "variable",
    [
        "PIP_TARGET",
        "PIP_PREFIX",
        "PIP_ROOT",
        "PIP_USER",
        "PIP_SRC",
        "PIP_REQUIRE_VIRTUALENV",
    ],
)
def test_an_inherited_pip_destination_is_dropped(monkeypatch, variable):
    # given
    monkeypatch.setenv(variable, "/elsewhere")

    # when
    environment = scrubbed_environment()

    # then
    assert variable not in environment


@pytest.mark.parametrize(
    "variable",
    [
        "PIP_INDEX_URL",
        "PIP_EXTRA_INDEX_URL",
        "PIP_TRUSTED_HOST",
        "PIP_CERT",
        "PIP_CLIENT_CERT",
        "PIP_PROXY",
        "PIP_TIMEOUT",
        "PIP_RETRIES",
        "PIP_FIND_LINKS",
        "PIP_NO_INDEX",
    ],
)
def test_an_index_or_network_setting_is_kept(monkeypatch, variable):
    # given
    monkeypatch.setenv(variable, "https://mirror.invalid/simple")

    # when
    environment = scrubbed_environment()

    # then
    assert environment[variable] == "https://mirror.invalid/simple"

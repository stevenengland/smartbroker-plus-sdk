"""Tests for the CLI-internal exceptions module."""

from __future__ import annotations

import smartbroker_plus_sdk
import smartbroker_plus_sdk.exceptions as public_exceptions
from smartbroker_plus_sdk._cli._exceptions import CliConfigurationError
from smartbroker_plus_sdk._cli._not_configured_error import NotConfiguredError


class TestCliConfigurationError:
    def test_subclasses_not_configured_error(self) -> None:
        assert issubclass(CliConfigurationError, NotConfiguredError)

    def test_carries_message(self) -> None:
        exc = CliConfigurationError("missing env")
        assert str(exc) == "missing env"
        assert exc.message == "missing env"

    def test_not_re_exported_from_top_level(self) -> None:
        assert not hasattr(smartbroker_plus_sdk, "CliConfigurationError")
        assert "CliConfigurationError" not in smartbroker_plus_sdk.__all__

    def test_not_re_exported_from_public_exceptions(self) -> None:
        assert not hasattr(public_exceptions, "CliConfigurationError")
        assert "CliConfigurationError" not in public_exceptions.__all__

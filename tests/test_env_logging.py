"""Library-mode SBP_LOG environment-variable logging configuration tests."""

from __future__ import annotations

import logging
from typing import Generator

import pytest

from smartbroker_plus_sdk import configure_library_logging
from smartbroker_plus_sdk._cli._logging_setup import _HANDLER_NAME
from smartbroker_plus_sdk._sbp_log import parse_sbp_log_tier
from smartbroker_plus_sdk._transport import _log_formatting as lf

_PARENT_LOGGER = "smartbroker_plus_sdk"
_TRANSPORT_LOGGER = "smartbroker_plus_sdk._transport._http_transport"


@pytest.fixture(autouse=True)
def reset_loggers_and_body_limit() -> Generator[None, None, None]:
    parent = logging.getLogger(_PARENT_LOGGER)
    transport = logging.getLogger(_TRANSPORT_LOGGER)
    saved_parent_level = parent.level
    saved_transport_level = transport.level
    for handler in list(parent.handlers):
        if getattr(handler, "name", None) == _HANDLER_NAME:
            parent.removeHandler(handler)
    yield
    for handler in list(parent.handlers):
        if getattr(handler, "name", None) == _HANDLER_NAME:
            parent.removeHandler(handler)
    parent.setLevel(saved_parent_level)
    transport.setLevel(saved_transport_level)
    lf.set_default_body_limit(lf.INTRINSIC_DEFAULT_BODY_LIMIT)


def _handler_count(logger: logging.Logger) -> int:
    return sum(1 for h in logger.handlers if getattr(h, "name", None) == _HANDLER_NAME)


class TestLibraryModeInfo:
    """AC1: SBP_LOG=info matches CLI -v tier."""

    def test_attaches_handler(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("SBP_LOG", "info")
        configure_library_logging()
        assert _handler_count(logging.getLogger(_PARENT_LOGGER)) == 1

    def test_sets_parent_to_info(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("SBP_LOG", "info")
        configure_library_logging()
        assert logging.getLogger(_PARENT_LOGGER).level == logging.INFO

    def test_sets_transport_to_debug(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("SBP_LOG", "info")
        configure_library_logging()
        assert logging.getLogger(_TRANSPORT_LOGGER).level == logging.DEBUG


class TestLibraryModeDebug:
    """AC1: SBP_LOG=debug matches CLI -vv tier."""

    def test_sets_parent_to_debug(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("SBP_LOG", "debug")
        configure_library_logging()
        assert logging.getLogger(_PARENT_LOGGER).level == logging.DEBUG

    def test_attaches_handler(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("SBP_LOG", "debug")
        configure_library_logging()
        assert _handler_count(logging.getLogger(_PARENT_LOGGER)) == 1


class TestLibraryModeTrace:
    """AC1: SBP_LOG=trace matches CLI -vvv tier."""

    def test_sets_body_limit_none(self, monkeypatch: pytest.MonkeyPatch) -> None:
        lf.set_default_body_limit(2000)
        monkeypatch.setenv("SBP_LOG", "trace")
        monkeypatch.delenv("SMARTBROKER_LOG_BODY_LIMIT", raising=False)
        configure_library_logging()
        assert lf.resolve_body_limit() is None

    def test_sets_parent_to_debug(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("SBP_LOG", "trace")
        configure_library_logging()
        assert logging.getLogger(_PARENT_LOGGER).level == logging.DEBUG


class TestLibraryModeCaseInsensitive:
    """AC1/AC3: valid values are case-insensitive."""

    def test_uppercase_info_accepted(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("SBP_LOG", "INFO")
        configure_library_logging()
        assert logging.getLogger(_PARENT_LOGGER).level == logging.INFO

    def test_mixed_case_debug_accepted(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("SBP_LOG", "Debug")
        configure_library_logging()
        assert logging.getLogger(_PARENT_LOGGER).level == logging.DEBUG


class TestLibraryModeUnset:
    """AC1: no SBP_LOG set → no-op."""

    def test_no_sbp_log_attaches_nothing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("SBP_LOG", raising=False)
        parent = logging.getLogger(_PARENT_LOGGER)
        before = len(parent.handlers)
        configure_library_logging()
        assert len(parent.handlers) == before


class TestInvalidSbpLog:
    """AC3: garbage value exits non-zero with locked message."""

    def test_garbage_exits_1_with_message(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as exc_info:
            parse_sbp_log_tier("garbage")
        assert exc_info.value.code == 1
        assert capsys.readouterr().err == (
            "SBP_LOG: unknown value 'garbage' (expected info|debug|trace)\n"
        )

    def test_arbitrary_casing_invalid_value_exits(self) -> None:
        with pytest.raises(SystemExit) as exc_info:
            parse_sbp_log_tier("Verbose")
        assert exc_info.value.code == 1

    def test_cli_logging_with_garbage_sbp_log_exits(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from smartbroker_plus_sdk._cli._logging_setup import configure_cli_logging

        monkeypatch.setenv("SBP_LOG", "garbage")
        with pytest.raises(SystemExit) as exc_info:
            configure_cli_logging(0)
        assert exc_info.value.code == 1

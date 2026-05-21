"""Unit tests for the _logging_setup helper module (not CLI-surface tests)."""

from __future__ import annotations

import logging
from typing import Generator

import pytest

from smartbroker_plus_sdk._cli._logging_setup import (
    _HANDLER_NAME,
    configure_cli_logging,
)
from smartbroker_plus_sdk._transport import _log_formatting as lf

_PARENT_LOGGER = "smartbroker_plus_sdk"
_TRANSPORT_LOGGER = "smartbroker_plus_sdk._transport._http_transport"
_LOGGING_TRANSPORT_LOGGER = "smartbroker_plus_sdk._transport._logging_transport"
_HTTPX_LOGGER = "httpx"
_HTTPCORE_LOGGER = "httpcore"


@pytest.fixture(autouse=True)
def reset_loggers_and_body_limit() -> Generator[None, None, None]:
    """Reset loggers and body-limit module default between tests."""
    parent = logging.getLogger(_PARENT_LOGGER)
    transport = logging.getLogger(_TRANSPORT_LOGGER)
    httpx_logger = logging.getLogger(_HTTPX_LOGGER)
    httpcore_logger = logging.getLogger(_HTTPCORE_LOGGER)
    saved_parent_level = parent.level
    saved_transport_level = transport.level
    saved_httpx_level = httpx_logger.level
    saved_httpcore_level = httpcore_logger.level
    for handler in list(parent.handlers):
        if getattr(handler, "name", None) == _HANDLER_NAME:
            parent.removeHandler(handler)
    yield
    for handler in list(parent.handlers):
        if getattr(handler, "name", None) == _HANDLER_NAME:
            parent.removeHandler(handler)
    parent.setLevel(saved_parent_level)
    transport.setLevel(saved_transport_level)
    httpx_logger.setLevel(saved_httpx_level)
    httpcore_logger.setLevel(saved_httpcore_level)
    lf.set_default_body_limit(lf.INTRINSIC_DEFAULT_BODY_LIMIT)


def _handler_count(logger: logging.Logger) -> int:
    return sum(1 for h in logger.handlers if getattr(h, "name", None) == _HANDLER_NAME)


class TestVerboseZero:
    def test_attaches_nothing(self) -> None:
        parent = logging.getLogger(_PARENT_LOGGER)
        before = len(parent.handlers)
        configure_cli_logging(0)
        assert len(parent.handlers) == before


class TestVerboseOne:
    def test_attaches_handler_at_verbose_1(self) -> None:
        parent = logging.getLogger(_PARENT_LOGGER)
        configure_cli_logging(1)
        assert _handler_count(parent) == 1

    def test_sets_transport_logger_to_debug(self) -> None:
        configure_cli_logging(1)
        assert logging.getLogger(_TRANSPORT_LOGGER).level == logging.DEBUG

    def test_sets_parent_logger_to_info(self) -> None:
        configure_cli_logging(1)
        # `-v` surfaces SDK INFO records (operator-meaningful events such
        # as the 2FA mint hint, user aborts, PKCE fallback). The transport
        # child is independently DEBUG (concise access lines); full wire
        # dumps still require `-vv`.
        assert logging.getLogger(_PARENT_LOGGER).level == logging.INFO


class TestVerboseTwo:
    def test_sets_parent_logger_to_debug(self) -> None:
        configure_cli_logging(2)
        assert logging.getLogger(_PARENT_LOGGER).level == logging.DEBUG

    def test_logging_transport_inherits_debug_via_parent(self) -> None:
        configure_cli_logging(2)
        log_xport = logging.getLogger(_LOGGING_TRANSPORT_LOGGER)
        # Effective level resolved via parent hierarchy.
        assert log_xport.getEffectiveLevel() == logging.DEBUG


class TestVerboseThree:
    def test_calls_set_default_body_limit_to_none(self) -> None:
        # Seed a non-None default so we can detect the override.
        lf.set_default_body_limit(2000)
        configure_cli_logging(3)
        # Resolve with no env var to read the module default directly.
        import os

        os.environ.pop("SMARTBROKER_LOG_BODY_LIMIT", None)
        assert lf.resolve_body_limit() is None

    def test_verbose_two_does_not_unlimit_bodies(self) -> None:
        lf.set_default_body_limit(2000)
        configure_cli_logging(2)
        import os

        os.environ.pop("SMARTBROKER_LOG_BODY_LIMIT", None)
        assert lf.resolve_body_limit() == 2000


class TestHandlerFormat:
    def test_handler_uses_message_only_format(self) -> None:
        configure_cli_logging(1)
        parent = logging.getLogger(_PARENT_LOGGER)
        handlers = [
            h for h in parent.handlers if getattr(h, "name", None) == _HANDLER_NAME
        ]
        assert len(handlers) == 1
        formatter = handlers[0].formatter
        assert formatter is not None
        record = logging.LogRecord(
            name="x",
            level=logging.DEBUG,
            pathname="",
            lineno=0,
            msg="hello",
            args=(),
            exc_info=None,
        )
        assert formatter.format(record) == "hello"


class TestIdempotent:
    def test_repeated_calls_do_not_duplicate_handler(self) -> None:
        parent = logging.getLogger(_PARENT_LOGGER)
        configure_cli_logging(2)
        assert _handler_count(parent) == 1
        configure_cli_logging(2)
        assert _handler_count(parent) == 1


class TestThirdPartyLoggersAtVvv:
    """AC1 + AC3: -vvv raises httpx/httpcore to DEBUG; lower tiers leave
    them at their library default."""

    def test_vvv_sets_httpx_logger_to_debug(self) -> None:
        configure_cli_logging(3)
        assert logging.getLogger(_HTTPX_LOGGER).level == logging.DEBUG

    def test_vvv_sets_httpcore_logger_to_debug(self) -> None:
        configure_cli_logging(3)
        assert logging.getLogger(_HTTPCORE_LOGGER).level == logging.DEBUG

    def test_vv_does_not_touch_httpx_logger(self) -> None:
        before = logging.getLogger(_HTTPX_LOGGER).level
        configure_cli_logging(2)
        assert logging.getLogger(_HTTPX_LOGGER).level == before

    def test_vv_does_not_touch_httpcore_logger(self) -> None:
        before = logging.getLogger(_HTTPCORE_LOGGER).level
        configure_cli_logging(2)
        assert logging.getLogger(_HTTPCORE_LOGGER).level == before

    def test_v_does_not_touch_httpx_logger(self) -> None:
        before = logging.getLogger(_HTTPX_LOGGER).level
        configure_cli_logging(1)
        assert logging.getLogger(_HTTPX_LOGGER).level == before

    def test_v_does_not_touch_httpcore_logger(self) -> None:
        before = logging.getLogger(_HTTPCORE_LOGGER).level
        configure_cli_logging(1)
        assert logging.getLogger(_HTTPCORE_LOGGER).level == before

    def test_default_does_not_touch_httpx_logger(self) -> None:
        before = logging.getLogger(_HTTPX_LOGGER).level
        configure_cli_logging(0)
        assert logging.getLogger(_HTTPX_LOGGER).level == before

    def test_default_does_not_touch_httpcore_logger(self) -> None:
        before = logging.getLogger(_HTTPCORE_LOGGER).level
        configure_cli_logging(0)
        assert logging.getLogger(_HTTPCORE_LOGGER).level == before


class TestVerboseClamp:
    """AC4: -vvvv+ clamps to tier 3 with no warning."""

    def test_verbose_4_unlimits_bodies_like_3(self) -> None:
        lf.set_default_body_limit(2000)
        configure_cli_logging(4)
        import os

        os.environ.pop("SMARTBROKER_LOG_BODY_LIMIT", None)
        assert lf.resolve_body_limit() is None

    def test_verbose_100_unlimits_bodies_like_3(self) -> None:
        lf.set_default_body_limit(2000)
        configure_cli_logging(100)
        import os

        os.environ.pop("SMARTBROKER_LOG_BODY_LIMIT", None)
        assert lf.resolve_body_limit() is None

    def test_verbose_4_sets_parent_debug(self) -> None:
        configure_cli_logging(4)
        assert logging.getLogger(_PARENT_LOGGER).level == logging.DEBUG


class TestCliEnvPrecedence:
    """AC2: CLI -v count wins over SBP_LOG when both set."""

    def test_cli_vv_wins_over_sbp_log_info(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("SBP_LOG", "info")
        configure_cli_logging(2)
        assert logging.getLogger(_PARENT_LOGGER).level == logging.DEBUG

    def test_sbp_log_used_when_verbose_zero(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("SBP_LOG", "debug")
        configure_cli_logging(0)
        assert logging.getLogger(_PARENT_LOGGER).level == logging.DEBUG

    def test_cli_v1_wins_over_sbp_log_trace(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        lf.set_default_body_limit(2000)
        monkeypatch.setenv("SBP_LOG", "trace")
        monkeypatch.delenv("SMARTBROKER_LOG_BODY_LIMIT", raising=False)
        configure_cli_logging(1)
        assert lf.resolve_body_limit() == 2000


class TestLibraryConsumerParity:
    def test_setting_parent_logger_debug_directly_works_without_cli(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        # When a library consumer enables DEBUG on the SDK parent, the
        # logging-transport child propagates and emits records, even
        # when configure_cli_logging is never called.
        log_xport = logging.getLogger(_LOGGING_TRANSPORT_LOGGER)
        with caplog.at_level(logging.DEBUG, logger=_LOGGING_TRANSPORT_LOGGER):
            log_xport.debug("library-mode-marker")
        assert any("library-mode-marker" in r.message for r in caplog.records)

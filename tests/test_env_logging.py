"""Library-mode SBP_LOG environment-variable logging configuration tests.

Library consumers opt into SDK logging purely by setting ``SBP_LOG`` in
the environment before constructing a client — there is no public
configuration helper to call. Constructing ``SmartbrokerClient`` or
``AsyncSmartbrokerClient`` resolves ``SBP_LOG`` once and applies the
matching tier; the CLI's ``-v`` path, when it ran first, wins.
"""

from __future__ import annotations

import logging
from typing import Generator

import pytest

from smartbroker_plus_sdk import AsyncSmartbrokerClient, SmartbrokerClient
from smartbroker_plus_sdk._cli._logging_setup import configure_cli_logging
from smartbroker_plus_sdk._logging import _HANDLER_NAME
from smartbroker_plus_sdk._sbp_log import parse_sbp_log_tier
from smartbroker_plus_sdk._transport import _log_formatting as lf

_PARENT_LOGGER = "smartbroker_plus_sdk"
_TRANSPORT_LOGGER = "smartbroker_plus_sdk._transport._http_transport"
_HTTPX_LOGGER = "httpx"
_HTTPCORE_LOGGER = "httpcore"

_BASE_URL = "http://test"
_TOKEN_URL = "http://test/token"


@pytest.fixture(autouse=True)
def reset_loggers_and_body_limit() -> Generator[None, None, None]:
    """Restore SDK / third-party logger state and body limit per test."""
    loggers = [
        logging.getLogger(name)
        for name in (_PARENT_LOGGER, _HTTPX_LOGGER, _HTTPCORE_LOGGER)
    ]
    saved_levels = {lg.name: lg.level for lg in loggers}
    saved_transport = logging.getLogger(_TRANSPORT_LOGGER).level

    def _strip_handlers() -> None:
        for lg in loggers:
            for handler in list(lg.handlers):
                if getattr(handler, "name", None) == _HANDLER_NAME:
                    lg.removeHandler(handler)

    _strip_handlers()
    yield
    _strip_handlers()
    for lg in loggers:
        lg.setLevel(saved_levels[lg.name])
    logging.getLogger(_TRANSPORT_LOGGER).setLevel(saved_transport)
    lf.set_default_body_limit(lf.INTRINSIC_DEFAULT_BODY_LIMIT)


def _handler_count(logger: logging.Logger) -> int:
    return sum(1 for h in logger.handlers if getattr(h, "name", None) == _HANDLER_NAME)


def _make_sync_client() -> SmartbrokerClient:
    return SmartbrokerClient(base_url=_BASE_URL, token_url=_TOKEN_URL)


def _make_async_client() -> AsyncSmartbrokerClient:
    return AsyncSmartbrokerClient(base_url=_BASE_URL, token_url=_TOKEN_URL)


class TestLibraryModeAutoConfig:
    """Constructing a client applies the SBP_LOG tier — no helper call."""

    def test_info_sets_parent_to_info(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("SBP_LOG", "info")
        _make_sync_client()
        assert logging.getLogger(_PARENT_LOGGER).level == logging.INFO

    def test_info_attaches_handler(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("SBP_LOG", "info")
        _make_sync_client()
        assert _handler_count(logging.getLogger(_PARENT_LOGGER)) == 1

    def test_info_sets_transport_to_debug(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("SBP_LOG", "info")
        _make_sync_client()
        assert logging.getLogger(_TRANSPORT_LOGGER).level == logging.DEBUG

    def test_debug_sets_parent_to_debug(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("SBP_LOG", "debug")
        _make_sync_client()
        assert logging.getLogger(_PARENT_LOGGER).level == logging.DEBUG

    def test_trace_unlimits_body(self, monkeypatch: pytest.MonkeyPatch) -> None:
        lf.set_default_body_limit(2000)
        monkeypatch.setenv("SBP_LOG", "trace")
        monkeypatch.delenv("SMARTBROKER_LOG_BODY_LIMIT", raising=False)
        _make_sync_client()
        assert lf.resolve_body_limit() is None

    def test_uppercase_value_accepted(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("SBP_LOG", "DEBUG")
        _make_sync_client()
        assert logging.getLogger(_PARENT_LOGGER).level == logging.DEBUG

    def test_unset_attaches_nothing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("SBP_LOG", raising=False)
        parent = logging.getLogger(_PARENT_LOGGER)
        before = len(parent.handlers)
        _make_sync_client()
        assert len(parent.handlers) == before
        assert _handler_count(parent) == 0


class TestLibraryModeAsyncParity:
    """AsyncSmartbrokerClient auto-configures identically to the sync client."""

    def test_async_client_construction_applies_tier(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("SBP_LOG", "debug")
        _make_async_client()
        assert logging.getLogger(_PARENT_LOGGER).level == logging.DEBUG
        assert _handler_count(logging.getLogger(_PARENT_LOGGER)) == 1


class TestLibraryModeReadOnce:
    """SBP_LOG is resolved once at first configuration; CLI -v wins."""

    def test_cli_verbosity_wins_over_sbp_log(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("SBP_LOG", "info")
        configure_cli_logging(2)
        _make_sync_client()
        # The CLI applied tier 2 first; client construction must not
        # downgrade the parent logger to the SBP_LOG=info tier.
        assert logging.getLogger(_PARENT_LOGGER).level == logging.DEBUG

    def test_second_client_does_not_restack_handler(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("SBP_LOG", "info")
        _make_sync_client()
        _make_sync_client()
        assert _handler_count(logging.getLogger(_PARENT_LOGGER)) == 1


class TestInvalidSbpLog:
    """An unknown SBP_LOG value exits non-zero with the locked message."""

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

    def test_client_construction_with_garbage_sbp_log_exits(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("SBP_LOG", "garbage")
        with pytest.raises(SystemExit) as exc_info:
            _make_sync_client()
        assert exc_info.value.code == 1

    def test_cli_logging_with_garbage_sbp_log_exits(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("SBP_LOG", "garbage")
        with pytest.raises(SystemExit) as exc_info:
            configure_cli_logging(0)
        assert exc_info.value.code == 1

"""Library-mode SBP_LOG environment-variable logging configuration tests.

Library consumers opt into SDK logging purely by setting ``SBP_LOG`` in
the environment before constructing a client — there is no public
configuration helper to call. Constructing ``SmartbrokerClient`` or
``AsyncSmartbrokerClient`` resolves ``SBP_LOG`` once and applies the
matching tier. The body limit each tier sets is pinned through the wire dump
in ``tests/transport/test_logging_body_limit.py`` and, for the trace tier,
``tests/cli/test_cli_verbose_body_limit.py``; the CLI's own ``-v`` precedence
lives under ``tests/cli/``. The trace tier lifts that limit for the rest of
the process, so a test applying it constructs its clients in a child process.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading
from typing import Callable, TextIO, Union

import pytest
from mockito import when

from smartbroker_plus_sdk import AsyncSmartbrokerClient, SmartbrokerClient

_PARENT_LOGGER = "smartbroker_plus_sdk"
_TRANSPORT_LOGGER = "smartbroker_plus_sdk._transport._http_transport"
_THIRD_PARTY = ("httpx", "httpcore")

_BASE_URL = "http://test"
_REAL_STREAM_HANDLER = logging.StreamHandler
_TOKEN_URL = "http://test/token"
_CHILD_TIMEOUT_S = 60
_TWO_TRACE_CLIENTS = f"""
import asyncio
import logging
from smartbroker_plus_sdk import AsyncSmartbrokerClient, SmartbrokerClient
SmartbrokerClient(base_url="{_BASE_URL}", token_url="{_TOKEN_URL}").close()
asyncio.run(
    AsyncSmartbrokerClient(base_url="{_BASE_URL}", token_url="{_TOKEN_URL}").aclose()
)
for name in {_THIRD_PARTY!r}:
    logging.getLogger(name).debug("%s frame", name)
"""
_OVERLAP_WAIT_S = 0.5

AnyClient = Union[SmartbrokerClient, AsyncSmartbrokerClient]


@pytest.fixture(autouse=True)
def default_logging(
    logging_state: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Start and end each test with the SDK loggers as found."""
    monkeypatch.delenv("SBP_LOG", raising=False)


def _child_env(**overrides: str) -> dict[str, str]:
    env = {key: env_value for key, env_value in os.environ.items() if key != "SBP_LOG"}
    env.update(overrides)
    return env


def _make_sync_client() -> SmartbrokerClient:
    return SmartbrokerClient(base_url=_BASE_URL, token_url=_TOKEN_URL)


def _make_async_client() -> AsyncSmartbrokerClient:
    return AsyncSmartbrokerClient(base_url=_BASE_URL, token_url=_TOKEN_URL)


def _handlers_added_by(construct: Callable[[], AnyClient]) -> list[logging.Handler]:
    parent = logging.getLogger(_PARENT_LOGGER)
    before = list(parent.handlers)
    construct()
    return [handler for handler in parent.handlers if handler not in before]


class TestLibraryModeAutoConfig:
    """Constructing a client applies the SBP_LOG tier — no helper call."""

    def test_info_sets_parent_to_info(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("SBP_LOG", "info")
        _make_sync_client()
        assert logging.getLogger(_PARENT_LOGGER).level == logging.INFO

    def test_info_attaches_one_stderr_handler(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("SBP_LOG", "info")
        added = _handlers_added_by(_make_sync_client)
        assert len(added) == 1
        assert isinstance(added[0], logging.StreamHandler)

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

    def test_uppercase_value_accepted(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("SBP_LOG", "DEBUG")
        _make_sync_client()
        assert logging.getLogger(_PARENT_LOGGER).level == logging.DEBUG

    def test_unset_attaches_nothing(self) -> None:
        assert _handlers_added_by(_make_sync_client) == []


class TestLibraryModeAsyncParity:
    """AsyncSmartbrokerClient auto-configures identically to the sync client."""

    def test_async_client_construction_applies_tier(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("SBP_LOG", "debug")
        added = _handlers_added_by(_make_async_client)
        assert logging.getLogger(_PARENT_LOGGER).level == logging.DEBUG
        assert len(added) == 1


class TestLibraryModeReadOnce:
    """SBP_LOG is resolved once, at first configuration."""

    def test_second_client_does_not_restack_handler(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("SBP_LOG", "info")
        _make_sync_client()
        assert _handlers_added_by(_make_sync_client) == []

    def test_two_threads_constructing_clients_attach_one_handler(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("SBP_LOG", "info")
        first_inside = threading.Event()
        second_inside = threading.Event()

        def _slow_handler(stream: TextIO) -> logging.Handler:
            if first_inside.is_set():
                second_inside.set()
            else:
                first_inside.set()
                second_inside.wait(_OVERLAP_WAIT_S)
            return _REAL_STREAM_HANDLER(stream)

        when(logging).StreamHandler(...).thenAnswer(_slow_handler)
        parent = logging.getLogger(_PARENT_LOGGER)
        before = list(parent.handlers)
        first = threading.Thread(target=_make_sync_client)
        first.start()
        first_inside.wait(_OVERLAP_WAIT_S)
        _make_async_client()
        first.join()

        added = [handler for handler in parent.handlers if handler not in before]
        assert len(added) == 1

    def test_a_second_trace_client_routes_each_httpx_record_once(self) -> None:
        child = subprocess.run(
            [sys.executable, "-c", _TWO_TRACE_CLIENTS],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=_child_env(SBP_LOG="trace"),
            timeout=_CHILD_TIMEOUT_S,
            check=False,
        )

        assert child.returncode == 0, child.stderr
        assert child.stderr == "httpx frame\nhttpcore frame\n"

    def test_a_later_value_has_no_effect(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("SBP_LOG", "info")
        _make_sync_client()
        monkeypatch.setenv("SBP_LOG", "debug")
        _make_async_client()
        assert logging.getLogger(_PARENT_LOGGER).level == logging.INFO


class TestInvalidSbpLog:
    """An unknown SBP_LOG value exits non-zero with the locked message."""

    @pytest.mark.parametrize("construct", [_make_sync_client, _make_async_client])
    def test_garbage_exits_1_with_message(
        self,
        construct: Callable[[], AnyClient],
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.setenv("SBP_LOG", "garbage")
        with pytest.raises(SystemExit) as exc_info:
            construct()
        assert exc_info.value.code == 1
        assert capsys.readouterr().err == (
            "SBP_LOG: unknown value 'garbage' (expected info|debug|trace)\n"
        )

    def test_arbitrary_casing_invalid_value_exits(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.setenv("SBP_LOG", "Verbose")
        with pytest.raises(SystemExit) as exc_info:
            _make_sync_client()
        assert exc_info.value.code == 1
        assert "unknown value 'Verbose'" in capsys.readouterr().err

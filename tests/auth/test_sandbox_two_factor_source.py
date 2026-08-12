"""Unit tests for the sandbox 2FA-source adapter's interactivity probe.

The adapter decides whether a fresh mint may block for device approval.
Getting that decision from the captured ``sys.stderr`` makes every run
under pytest look headless, so the probe reads the process's real
stderr instead; these tests pin both halves of that behaviour.
"""

from __future__ import annotations

import logging
import sys
import time
from pathlib import Path
from typing import Any

import pytest
from mockito import mock, unstub, when

from smartbroker_plus_sdk import FileTokenCache
from smartbroker_plus_sdk import Token, TokenStatus, TwoFactorClient
from smartbroker_plus_sdk.exceptions import InteractiveApprovalRequired
from tests.sandbox._two_factor_source import (  # private-import-allow: test-suite-internal helper
    load_sandbox_two_factor_token,
)

_CACHE_KEY = "https://api.sand.example|sandbox-client"


class _Stream:
    """A stderr stand-in that reports a fixed ``isatty``."""

    def __init__(self, *, tty: bool) -> None:
        self._tty = tty

    def isatty(self) -> bool:
        return self._tty


def _patch_streams(mp: pytest.MonkeyPatch, *, real: object) -> None:
    """Point the probe at ``real`` while stderr looks like pytest capture."""
    mp.setattr(sys, "stderr", _Stream(tty=False))  # mockito-allow: module attr
    mp.setattr(sys, "__stderr__", real)  # mockito-allow: module attr


def _mint_kwargs() -> dict[str, Any]:
    """Return mint kwargs whose client approves a freshly minted token."""
    pending = Token(
        id="fresh-id",
        status=TokenStatus.PENDING,
        iat=int(time.time()),
        exp=int(time.time() + 1800),
    )
    client = mock(TwoFactorClient)
    when(client).create_token("bearer").thenReturn(pending)
    when(client).get_token_status("fresh-id", "bearer").thenReturn(TokenStatus.APPROVED)
    return {"client": client, "bearer_token": "bearer"}


class TestSandboxTwoFactorInteractivity:
    def test_explicit_interactive_mints_regardless_of_the_terminal(
        self, tmp_path: Path
    ) -> None:
        """An explicit ``interactive=True`` never consults a stream.

        Callers driving a stubbed token service need the mint branch
        without a terminal anywhere in the picture.
        """
        try:
            token_id = load_sandbox_two_factor_token(
                cache=FileTokenCache(tmp_path),
                mint_kwargs=_mint_kwargs(),
                env={},
                cache_key=_CACHE_KEY,
                interactive=True,
            )

            assert token_id == "fresh-id"
        finally:
            unstub()

    def test_probe_reads_the_real_stderr_not_the_captured_one(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Capture replaces ``sys.stderr``; the terminal is still there.

        Under pytest's default capture ``sys.stderr.isatty()`` is always
        ``False``, which would deny an operator sitting at a terminal
        the chance to approve the push.
        """
        try:
            _patch_streams(monkeypatch, real=_Stream(tty=True))

            token_id = load_sandbox_two_factor_token(
                cache=FileTokenCache(tmp_path),
                mint_kwargs=_mint_kwargs(),
                env={},
                cache_key=_CACHE_KEY,
            )

            assert token_id == "fresh-id"
        finally:
            unstub()

    def test_headless_run_still_refuses_to_block_on_approval(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        try:
            _patch_streams(monkeypatch, real=_Stream(tty=False))

            with caplog.at_level(logging.WARNING):
                with pytest.raises(InteractiveApprovalRequired):
                    load_sandbox_two_factor_token(
                        cache=FileTokenCache(tmp_path),
                        mint_kwargs=_mint_kwargs(),
                        env={},
                        cache_key=_CACHE_KEY,
                    )
        finally:
            unstub()

    def test_absent_real_stderr_is_treated_as_headless(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """``sys.__stderr__`` is ``None`` when the process has no console."""
        try:
            _patch_streams(monkeypatch, real=None)

            with caplog.at_level(logging.WARNING):
                with pytest.raises(InteractiveApprovalRequired):
                    load_sandbox_two_factor_token(
                        cache=FileTokenCache(tmp_path),
                        mint_kwargs=_mint_kwargs(),
                        env={},
                        cache_key=_CACHE_KEY,
                    )
        finally:
            unstub()

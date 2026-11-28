"""How much of a body the wire dump shows, as a caller reads it.

A rendered body longer than the limit is cut there and ends with a suffix
naming the size of the whole body in bytes. The limit is 2000 characters, and
``SMARTBROKER_LOG_BODY_LIMIT`` overrides it (``0`` lifts it; an empty or
non-integer value is ignored). Rendering by content type and masking live in
``test_logging_transport.py``.

The trace tier lifts the limit for the rest of the process, so it is pinned
in a process of its own, in ``tests/cli/test_cli_verbose_body_limit.py``.
"""

import logging

import pytest

from tests._fake_broker import (
    FakeBroker,
)
from tests.transport._wire import (
    DUMP_LOGGERS,
    FLAVOURS,
    answer,
    get_void,
    owned_client,
    settle,
)

_LIMIT_ENV = "SMARTBROKER_LOG_BODY_LIMIT"
_DEFAULT_LIMIT = 2000
_BODY_MARKER = "\n    body:\n      "


@pytest.fixture(autouse=True)
def default_logging(
    logging_state: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Start from no SDK logging configuration and the default body limit."""
    monkeypatch.delenv("SBP_LOG", raising=False)
    monkeypatch.delenv(_LIMIT_ENV, raising=False)


def _text(body: str) -> FakeBroker:
    broker = FakeBroker()
    answer(
        broker,
        get_void,
        content=body.encode("utf-8"),
        headers={"Content-Type": "text/plain"},
    )
    return broker


async def _shown(flavour: str, body: str, caplog: pytest.LogCaptureFixture) -> str:
    """The body a fresh client's response dump shows for a text body."""
    client = owned_client(flavour, _text(body))
    logger = DUMP_LOGGERS[flavour]
    with caplog.at_level(logging.DEBUG, logger=logger):
        await settle(get_void(client))
    caplog_dumps = [r.getMessage() for r in caplog.records if r.name == logger]
    caplog.clear()
    return caplog_dumps[-1].partition(_BODY_MARKER)[2]


def _cut(body: str, limit: int) -> str:
    byte_count = len(body.encode("utf-8"))
    return f"{body[:limit]}… (truncated, {byte_count} bytes total)"


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", FLAVOURS)
class TestDefaultLimit:
    async def test_a_body_at_the_default_limit_is_shown_whole(
        self, flavour: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        body = "x" * _DEFAULT_LIMIT

        assert await _shown(flavour, body, caplog) == body

    async def test_a_body_past_the_default_limit_is_cut_there(
        self, flavour: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        body = "x" * (_DEFAULT_LIMIT + 1)

        assert await _shown(flavour, body, caplog) == _cut(body, _DEFAULT_LIMIT)

    @pytest.mark.parametrize("ignored", ["", "not-a-number"])
    async def test_an_unusable_override_keeps_the_default(
        self,
        flavour: str,
        ignored: str,
        caplog: pytest.LogCaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv(_LIMIT_ENV, ignored)
        body = "x" * (_DEFAULT_LIMIT + 1)

        assert await _shown(flavour, body, caplog) == _cut(body, _DEFAULT_LIMIT)


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", FLAVOURS)
class TestOverride:
    async def test_a_body_under_the_limit_is_shown_whole(
        self,
        flavour: str,
        caplog: pytest.LogCaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv(_LIMIT_ENV, "10")

        assert await _shown(flavour, "abc", caplog) == "abc"

    async def test_a_body_at_the_limit_is_shown_whole(
        self,
        flavour: str,
        caplog: pytest.LogCaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv(_LIMIT_ENV, "6")

        assert await _shown(flavour, "abcdef", caplog) == "abcdef"

    async def test_a_body_past_the_limit_is_cut_with_its_byte_count(
        self,
        flavour: str,
        caplog: pytest.LogCaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv(_LIMIT_ENV, "4")

        shown = await _shown(flavour, "abcdefghij", caplog)

        assert shown == "abcd… (truncated, 10 bytes total)"

    async def test_the_suffix_counts_bytes_not_characters(
        self,
        flavour: str,
        caplog: pytest.LogCaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv(_LIMIT_ENV, "2")

        shown = await _shown(flavour, "äöüäöü", caplog)

        assert shown == "äö… (truncated, 12 bytes total)"

    async def test_zero_lifts_the_limit(
        self,
        flavour: str,
        caplog: pytest.LogCaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv(_LIMIT_ENV, "0")
        body = "x" * 5000

        assert await _shown(flavour, body, caplog) == body

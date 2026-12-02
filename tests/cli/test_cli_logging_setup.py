"""Which verbosity tier a run applies, and what each tier lifts.

``-v`` / ``-vv`` / ``-vvv`` and ``SBP_LOG`` select a tier; docs/logging.md
maps each tier to the levels of the documented loggers. The levels are read
while the run is in flight — from inside the broker's answer — because the
harness puts every logger back once the run ends, as a fresh process would.

The trace tier also lifts the wire dump's body limit, which is process-global
and has no public reset, so a trace run is a process of its own
(``fresh_sbplus``). Its levels cannot be probed from here; what it lifts is
read off the child's stderr instead: the ``httpx`` and ``httpcore`` records
and the whole body.
"""

from __future__ import annotations

import logging
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field

import httpx
import pytest

from tests._fake_broker import (
    B2B,
    FakeBroker,
)
from tests._seeding import (
    Seeder,
)
from tests._token_state import (
    FRESH,
)
from tests._wire_shapes import (
    portfolio_json,
)
from tests.cli._fresh_sbplus import (
    FreshSbplus,
)
from tests.cli._harness import (
    CliResult,
    Sbplus,
)

_PARENT = "smartbroker_plus_sdk"
_HTTP_TRANSPORT = "smartbroker_plus_sdk._transport._http_transport"
_LOGGING_TRANSPORT = "smartbroker_plus_sdk._transport._logging_transport"
_HTTPX = "httpx"
_HTTPCORE = "httpcore"
_LOGGERS = (_PARENT, _HTTP_TRANSPORT, _LOGGING_TRANSPORT, _HTTPX, _HTTPCORE)
_THIRD_PARTY = (_HTTPX, _HTTPCORE)
_PORTFOLIOS = f"{B2B}/portfolios"
_LONG_NAME = "N" * 4000
_TRUNCATED = "(truncated,"
_WIRE_DUMP = "--> GET "
_HTTPX_RECORD = "HTTP Request: GET"
_HTTPCORE_RECORD = "connect_tcp.started"
_HEARTBEAT = re.compile(
    rf"^HTTP GET {re.escape(_PORTFOLIOS)} -> 200 \(\d+ ms\)$", re.MULTILINE
)
_TIER_ONE = ("-v",)
_TIER_TWO = ("-vv",)
_TIER_THREE = ("-vvv",)
_NO_FLAG: tuple[str, ...] = ()


@dataclass
class _LevelProbe:
    """Logger levels as the broker saw them, mid-run."""

    level: dict[str, int] = field(default_factory=dict)
    effective: dict[str, int] = field(default_factory=dict)
    handlers: dict[str, int] = field(default_factory=dict)

    def answer(self, request: httpx.Request) -> httpx.Response:
        for name in _LOGGERS:
            logger = logging.getLogger(name)
            self.level[name] = logger.level
            self.effective[name] = logger.getEffectiveLevel()
            self.handlers[name] = len(logger.handlers)
        return httpx.Response(200, json=[portfolio_json(portfolioName=_LONG_NAME)])


def _baseline() -> _LevelProbe:
    probe = _LevelProbe()
    probe.answer(httpx.Request("GET", "https://unused.test"))
    return probe


def _list_portfolios(
    sbplus: Sbplus,
    seed: Seeder,
    broker: FakeBroker,
    flags: tuple[str, ...],
    sbp_log: str | None = None,
) -> tuple[CliResult, _LevelProbe]:
    seed.credential()
    probe = _LevelProbe()
    broker.on("GET", _PORTFOLIOS, answer=probe.answer)
    env = {} if sbp_log is None else {"SBP_LOG": sbp_log}
    result = sbplus(*flags, "-o", "json", "portfolios", "list", env=env)
    assert result.exit_code == 0, result.output
    return result, probe


class TestNoTier:
    def test_without_flag_or_sbp_log_nothing_is_lifted_or_printed(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        before = _baseline()

        result, probe = _list_portfolios(sbplus, seed, broker, _NO_FLAG)

        assert probe.level == before.level
        assert probe.handlers == before.handlers
        assert result.stderr == ""

    def test_an_empty_sbp_log_selects_no_tier(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        before = _baseline()

        result, probe = _list_portfolios(sbplus, seed, broker, _NO_FLAG, sbp_log="")

        assert probe.level == before.level
        assert result.stderr == ""


class TestTierOne:
    def test_lifts_the_parent_to_info_and_the_http_transport_to_debug(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _, probe = _list_portfolios(sbplus, seed, broker, _TIER_ONE)

        assert probe.level[_PARENT] == logging.INFO
        assert probe.level[_HTTP_TRANSPORT] == logging.DEBUG
        assert probe.effective[_LOGGING_TRANSPORT] == logging.INFO

    def test_prints_bare_messages_without_level_or_logger_name(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        result, _ = _list_portfolios(sbplus, seed, broker, _TIER_ONE)

        assert len(_HEARTBEAT.findall(result.stderr)) == 1, result.stderr
        assert "DEBUG" not in result.stderr
        assert _PARENT not in result.stderr
        assert _WIRE_DUMP not in result.stderr


class TestTierTwo:
    def test_lifts_the_parent_and_so_the_logging_transport_to_debug(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        result, probe = _list_portfolios(sbplus, seed, broker, _TIER_TWO)

        assert probe.level[_PARENT] == logging.DEBUG
        assert probe.effective[_LOGGING_TRANSPORT] == logging.DEBUG
        assert _WIRE_DUMP in result.stderr


@pytest.mark.parametrize(
    "flags",
    [
        pytest.param(_NO_FLAG, id="default"),
        pytest.param(_TIER_ONE, id="v"),
        pytest.param(_TIER_TWO, id="vv"),
    ],
)
def test_tiers_below_trace_leave_httpx_and_httpcore_alone(
    sbplus: Sbplus, seed: Seeder, broker: FakeBroker, flags: tuple[str, ...]
) -> None:
    before = _baseline()

    _, probe = _list_portfolios(sbplus, seed, broker, flags)

    for name in _THIRD_PARTY:
        assert probe.level[name] == before.level[name], name
        assert probe.handlers[name] == before.handlers[name], name


@pytest.mark.parametrize(
    ("flags", "sbp_log"),
    [
        pytest.param(_TIER_THREE, None, id="vvv"),
        pytest.param(("-vvvv",), None, id="vvvv-clamps"),
        pytest.param((f"-{'v' * 100}",), None, id="hundred-v-clamps"),
        pytest.param(_NO_FLAG, "TRACE", id="sbp-log-trace-any-case"),
        pytest.param(_TIER_THREE, "foo", id="vvv-beside-an-unknown-sbp-log"),
    ],
)
def test_trace_lifts_httpx_and_httpcore_and_dumps_whole_bodies(
    fresh_sbplus: FreshSbplus,
    seed: Seeder,
    broker: FakeBroker,
    flags: tuple[str, ...],
    sbp_log: str | None,
) -> None:
    seed.credential(base_url=fresh_sbplus.base_url)
    broker.on("GET", _PORTFOLIOS, json=[portfolio_json(portfolioName=_LONG_NAME)])
    env = {} if sbp_log is None else {"SBP_LOG": sbp_log}

    result = fresh_sbplus(*flags, "-o", "json", "portfolios", "list", env=env)

    assert result.returncode == 0, result.stderr
    assert _WIRE_DUMP in result.stderr
    assert _HTTPX_RECORD in result.stderr
    assert _HTTPCORE_RECORD in result.stderr
    assert _LONG_NAME in result.stderr
    assert _TRUNCATED not in result.stderr


class TestSbpLog:
    @pytest.mark.parametrize(
        "sbp_log,parent_level",
        [
            pytest.param("info", logging.INFO, id="info"),
            pytest.param("Debug", logging.DEBUG, id="debug-any-case"),
        ],
    )
    def test_selects_the_tier_when_no_flag_is_given(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        sbp_log: str,
        parent_level: int,
    ) -> None:
        _, probe = _list_portfolios(sbplus, seed, broker, _NO_FLAG, sbp_log=sbp_log)

        assert probe.level[_PARENT] == parent_level

    def test_an_unknown_value_exits_non_zero_with_the_documented_message(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.credential()

        result = sbplus("portfolios", "list", env={"SBP_LOG": "foo"})

        assert result.exit_code == 1
        assert result.stderr == (
            "SBP_LOG: unknown value 'foo' (expected info|debug|trace)\n"
        )
        assert broker.requests == []

    @pytest.mark.parametrize(
        ("flags", "parent_level"),
        [
            pytest.param(_TIER_ONE, logging.INFO, id="v"),
            pytest.param(_TIER_TWO, logging.DEBUG, id="vv"),
        ],
    )
    def test_an_unknown_value_is_not_read_beside_a_flag(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        flags: tuple[str, ...],
        parent_level: int,
    ) -> None:
        result, probe = _list_portfolios(sbplus, seed, broker, flags, sbp_log="foo")

        assert probe.level[_PARENT] == parent_level
        assert "SBP_LOG" not in result.stderr


class TestFlagBeatsSbpLog:
    def test_vv_wins_over_sbp_log_info(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        result, probe = _list_portfolios(
            sbplus, seed, broker, _TIER_TWO, sbp_log="info"
        )

        assert probe.level[_PARENT] == logging.DEBUG
        assert _WIRE_DUMP in result.stderr

    def test_v_wins_over_sbp_log_trace(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        before = _baseline()

        result, probe = _list_portfolios(
            sbplus, seed, broker, _TIER_ONE, sbp_log="trace"
        )

        assert probe.level[_PARENT] == logging.INFO
        assert probe.level[_HTTPX] == before.level[_HTTPX]
        assert _WIRE_DUMP not in result.stderr
        assert len(_HEARTBEAT.findall(result.stderr)) == 1, result.stderr


class TestIdempotent:
    def test_flag_and_sbp_log_together_attach_one_handler(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        before = _baseline()

        result, probe = _list_portfolios(
            sbplus, seed, broker, _TIER_TWO, sbp_log="debug"
        )

        assert probe.handlers[_PARENT] == before.handlers[_PARENT] + 1
        assert result.stderr.count(_WIRE_DUMP) == 1, result.stderr
        assert len(_HEARTBEAT.findall(result.stderr)) == 1, result.stderr


_NO_LOCK_WARNING = (
    "The token cache's filesystem does not support file locks; concurrent"
    " writers are not serialised, so one may drop another's update."
)
_CHILD_TIMEOUT_S = 60
# Fails every flock as a filesystem without locks does, then starts the CLI
# as `python -m smartbroker_plus_sdk` would. Nothing configures logging here.
_SBPLUS_WITHOUT_LOCKS = """
import errno
import fcntl
import os
import runpy
import sys


def refuse(fd, operation):
    raise OSError(errno.ENOLCK, os.strerror(errno.ENOLCK))


fcntl.flock = refuse
sys.argv[0] = "sbplus"
runpy.run_module("smartbroker_plus_sdk", run_name="__main__")
"""


def _sbplus_without_locks(seed: Seeder, *argv: str) -> subprocess.CompletedProcess[str]:
    env = {
        key: env_value
        for key, env_value in os.environ.items()
        if not key.startswith(("SMARTBROKER_", "SBP_"))
    }
    env.update({"SMARTBROKER_CACHE_DIR": str(seed.cache_dir), "NO_COLOR": "1"})
    return subprocess.run(
        [sys.executable, "-c", _SBPLUS_WITHOUT_LOCKS, *argv],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        stdin=subprocess.DEVNULL,
        timeout=_CHILD_TIMEOUT_S,
        check=False,
    )


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX flock path")
class TestACacheThatCannotLock:
    @pytest.mark.parametrize("flags", [_NO_FLAG, _TIER_ONE], ids=["default", "v"])
    def test_the_operator_is_warned_once_per_run(
        self, seed: Seeder, flags: tuple[str, ...]
    ) -> None:
        seed.without_prefs("https://api.one.example", token=FRESH)
        seed.without_prefs("https://api.two.example", token=FRESH, active=False)

        child = _sbplus_without_locks(seed, *flags, "auth", "logout", "--all")

        assert child.returncode == 0, child.stderr
        assert " ".join(child.stderr.split()).count(_NO_LOCK_WARNING) == 1, child.stderr
        assert seed.cached_keys() == []

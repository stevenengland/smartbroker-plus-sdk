"""The wire dump's body limit, as the tier of one run sets it.

``-vv`` cuts a long body at the default limit; ``-vvv`` and
``SBP_LOG=trace`` lift it, and ``SMARTBROKER_LOG_BODY_LIMIT`` still wins
over the trace tier. The limit is process-global and nothing public puts it
back once lifted, so every trace run here is a process of its own
(``fresh_sbplus``), as it is for an operator.
"""

from __future__ import annotations

import pytest

from tests._fake_broker import (
    B2B,
    FakeBroker,
)
from tests._seeding import (
    Seeder,
)
from tests._wire_shapes import (
    portfolio_json,
)
from tests.cli._fresh_sbplus import (
    FreshSbplus,
)
from tests.cli._harness import (
    Sbplus,
)

_TRUNCATED = "(truncated,"
_LONG_NAME = "N" * 4000
_PORTFOLIOS = f"{B2B}/portfolios"
_LIST = ("-o", "json", "portfolios", "list")


def _serve_a_long_body(broker: FakeBroker) -> None:
    broker.on("GET", _PORTFOLIOS, json=[portfolio_json(portfolioName=_LONG_NAME)])


@pytest.mark.parametrize(
    ("flags", "env"),
    [
        pytest.param(("-vvv",), {}, id="vvv"),
        pytest.param((), {"SBP_LOG": "trace"}, id="sbp-log-trace"),
    ],
)
def test_trace_dumps_the_whole_body(
    fresh_sbplus: FreshSbplus,
    seed: Seeder,
    broker: FakeBroker,
    flags: tuple[str, ...],
    env: dict[str, str],
) -> None:
    seed.credential(base_url=fresh_sbplus.base_url)
    _serve_a_long_body(broker)

    result = fresh_sbplus(*flags, *_LIST, env=env)

    assert result.returncode == 0, result.stderr
    assert _LONG_NAME in result.stderr
    assert _TRUNCATED not in result.stderr


def test_the_override_wins_over_trace(
    fresh_sbplus: FreshSbplus, seed: Seeder, broker: FakeBroker
) -> None:
    seed.credential(base_url=fresh_sbplus.base_url)
    _serve_a_long_body(broker)

    result = fresh_sbplus("-vvv", *_LIST, env={"SMARTBROKER_LOG_BODY_LIMIT": "500"})

    assert result.returncode == 0, result.stderr
    assert _TRUNCATED in result.stderr
    assert _LONG_NAME not in result.stderr


def test_debug_truncates_a_long_body(
    sbplus: Sbplus, seed: Seeder, broker: FakeBroker
) -> None:
    seed.credential()
    _serve_a_long_body(broker)

    result = sbplus("-vv", *_LIST)

    assert result.exit_code == 0, result.output
    assert _TRUNCATED in result.stderr
    assert _LONG_NAME not in result.stderr

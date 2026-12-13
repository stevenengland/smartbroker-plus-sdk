"""Tests for CLI-wide TTY stdout autodetect (old#311)."""

from __future__ import annotations

import json

import pytest

from tests._fake_broker import (
    B2B,
    FakeBroker,
)
from tests._wire_shapes import (
    order_json,
)
from tests.cli._harness import (
    Sbplus,
)

_LIST_ARGS = ("orders", "list", "--portfolio", "P1")


@pytest.fixture()
def serve(serve: FakeBroker) -> FakeBroker:
    """A logged-in sandbox credential and one open order to list."""
    serve.on(
        "GET",
        f"{B2B}/portfolios/P1/orders/{{scope}}",
        json={"items": [order_json()], "total": 1, "size": 1},
    )
    return serve


class TestTtyAutodetect:
    def test_non_tty_without_output_flag_emits_json(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        """Non-TTY stdout, no -o → JSON."""
        result = sbplus(*_LIST_ARGS)

        assert result.exit_code == 0, result.output
        assert json.loads(result.stdout)[0]["number"] == "ORD0001"

    def test_tty_without_output_flag_emits_table(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        """TTY stdout, no -o → table (not JSON)."""
        result = sbplus(*_LIST_ARGS, stdout_tty=True)

        assert result.exit_code == 0, result.output
        assert "ORD0001" in result.stdout
        with pytest.raises(json.JSONDecodeError):
            json.loads(result.stdout)

    def test_explicit_short_flag_table_overrides_non_tty(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        """Explicit -o table in non-TTY → table (autodetect does not override)."""
        result = sbplus("-o", "table", *_LIST_ARGS)

        assert result.exit_code == 0, result.output
        with pytest.raises(json.JSONDecodeError):
            json.loads(result.stdout)

    def test_long_form_equals_flag_treated_as_explicit(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        """--output=table (long form, = syntax) in non-TTY → table, same as -o table."""
        result = sbplus("--output=table", *_LIST_ARGS)

        assert result.exit_code == 0, result.output
        with pytest.raises(json.JSONDecodeError):
            json.loads(result.stdout)

    def test_explicit_json_on_a_tty_stays_json(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        """Explicit -o json on a TTY → JSON (autodetect only fills a gap)."""
        result = sbplus("-o", "json", *_LIST_ARGS, stdout_tty=True)

        assert result.exit_code == 0, result.output
        assert json.loads(result.stdout)[0]["number"] == "ORD0001"

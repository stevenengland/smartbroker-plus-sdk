"""Tests for tools/tests.py ``_is_relevant_pytest_line``.

The classifier distinguishes pytest's own report lines (FAILED/ERROR on
test ids or paths, collection errors, summary blocks) from pytest's
captured-log replay format (``ERROR    <logger>:<file>:<line>``, with
fixed-width padding between level and logger). Only the former is
relevant terminal noise during a ``--short`` run.
"""

from __future__ import annotations

from importlib import util as importlib_util
from pathlib import Path
from types import ModuleType


def _load_tools_tests() -> ModuleType:
    repo_root = Path(__file__).resolve().parent.parent.parent
    module_path = repo_root / "tools" / "tests.py"
    spec = importlib_util.spec_from_file_location("_tools_tests", module_path)
    assert spec is not None and spec.loader is not None
    module = importlib_util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mod = _load_tools_tests()
classify = mod._is_relevant_pytest_line


# ── Captured-log replay format MUST be filtered out (returns False) ──────────


def test_replay_error_with_logger_padding_is_filtered() -> None:
    line = "ERROR    smartbroker_plus_sdk._client:_client.py:42 boom"
    assert classify(line) is False


def test_replay_warning_with_logger_padding_is_filtered() -> None:
    line = "WARNING  smartbroker_plus_sdk._client:_client.py:42 hmm"
    assert classify(line) is False


def test_replay_critical_with_logger_padding_is_filtered() -> None:
    line = "CRITICAL smartbroker_plus_sdk._client:_client.py:42 oops"
    assert classify(line) is False


# ── Pytest's own report lines remain relevant (returns True) ─────────────────


def test_failed_nodeid_is_relevant() -> None:
    line = "FAILED tests/test_foo.py::test_bar - AssertionError: x"
    assert classify(line) is True


def test_error_on_test_nodeid_is_relevant() -> None:
    line = "ERROR tests/test_foo.py::test_bar - RuntimeError: setup"
    assert classify(line) is True


def test_collection_error_on_path_is_relevant() -> None:
    line = "ERROR tests/test_foo.py - ImportError: no module named x"
    assert classify(line) is True


def test_failure_detail_line_relevant() -> None:
    assert classify("E   AssertionError: nope") is True


def test_summary_counts_line_relevant() -> None:
    assert classify("1 failed, 12 passed in 3.21s") is True

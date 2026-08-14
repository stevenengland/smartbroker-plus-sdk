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


# ── A run that selected nothing must not disappear (returns True) ────────────


def test_pure_deselection_summary_is_relevant() -> None:
    line = "=========== 3 deselected in 0.11s ==========="
    assert classify(line) is True


def test_unpadded_pure_deselection_summary_is_relevant() -> None:
    assert classify("3 deselected in 0.11s") is True


def test_pure_deselection_summary_with_a_warning_is_relevant() -> None:
    """pytest folds other counts into the summary, pushing ``in`` off the
    deselection count; the line still reports an empty run."""
    line = "======= 1 deselected, 1 warning in 0.01s ======="
    assert classify(line) is True


def test_zero_selected_collection_line_is_relevant() -> None:
    assert classify("collected 3 items / 3 deselected / 0 selected") is True


def test_no_tests_ran_summary_is_relevant() -> None:
    assert classify("========== no tests ran in 0.01s ==========") is True


def test_no_tests_collected_summary_is_relevant() -> None:
    assert classify("no tests collected (7 deselected) in 0.05s") is True


# ── Runs that did select tests gain no new noise (returns False) ─────────────


def test_plain_collection_line_stays_filtered() -> None:
    assert classify("collected 2681 items") is False


def test_partial_deselection_collection_line_stays_filtered() -> None:
    line = "collected 2700 items / 2681 deselected / 19 selected"
    assert classify(line) is False

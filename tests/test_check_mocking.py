"""Tests for tools/check_mocking.py — repo-local mockito-only guard.

Regex behavior is exercised against in-memory strings via ``scan_text``;
the directory-walking layer gets one on-disk integration test rooted in
``/tmp`` so pytest's basetemp (``tests/test_temp/``) can't re-collect the
synthetic fixtures.
"""

from __future__ import annotations

import io
import tempfile
from contextlib import redirect_stdout
from importlib import util as importlib_util
from pathlib import Path
from types import ModuleType


def _load_check_mocking() -> ModuleType:
    repo_root = Path(__file__).resolve().parent.parent
    module_path = repo_root / "tools" / "check_mocking.py"
    spec = importlib_util.spec_from_file_location("_tools_check_mocking", module_path)
    assert spec is not None and spec.loader is not None
    module = importlib_util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


guard = _load_check_mocking()


# ── Regex behavior (pure, no filesystem) ──────────────────────────────────────


def test_flags_from_unittest_mock_import() -> None:
    hits = guard.scan_text("from unittest.mock import patch\n")
    assert hits == [(1, "unittest.mock import")]


def test_flags_import_unittest_mock() -> None:
    hits = guard.scan_text("import unittest.mock\n")
    assert hits == [(1, "unittest.mock import")]


def test_flags_bare_import_mock() -> None:
    hits = guard.scan_text("import mock\n")
    assert hits == [(1, "mock import")]


def test_flags_from_mock_import() -> None:
    hits = guard.scan_text("from mock import patch\n")
    assert hits == [(1, "mock import")]


def test_flags_monkeypatch_setattr() -> None:
    call = "monkeypatch.setattr(o, 'a', 1)"  # mockito-allow: regex fixture
    body = "def f(monkeypatch):\n    {0}\n".format(call)
    hits = guard.scan_text(body)
    assert hits == [(2, "monkeypatch.setattr")]


def test_permits_monkeypatch_safe_attrs() -> None:
    body = (
        "def f(monkeypatch):\n"
        "    monkeypatch.setenv('K', 'V')\n"
        "    monkeypatch.delenv('K', raising=False)\n"
        "    monkeypatch.setitem({}, 'k', 'v')\n"
        "    monkeypatch.delitem({}, 'k', raising=False)\n"
        "    monkeypatch.syspath_prepend('/tmp')\n"
        "    monkeypatch.chdir('/tmp')\n"
    )
    assert guard.scan_text(body) == []


def test_allowlist_with_reason_silences() -> None:
    body = "monkeypatch.setattr(o, 'a', 1)  # mockito-allow: legacy\n"
    assert guard.scan_text(body) == []


def test_allowlist_empty_reason_still_fails() -> None:
    body = "monkeypatch.setattr(o, 'a', 1)  # mockito-allow:\n"
    assert guard.scan_text(body) == [(1, "monkeypatch.setattr")]


def test_allowlist_whitespace_reason_still_fails() -> None:
    body = "monkeypatch.setattr(o, 'a', 1)  # mockito-allow:   \n"
    assert guard.scan_text(body) == [(1, "monkeypatch.setattr")]


# ── Diagnostic format (CLI surface) ───────────────────────────────────────────


def test_main_emits_path_line_what_and_hint() -> None:
    with tempfile.TemporaryDirectory(dir="/tmp") as raw:
        root = Path(raw)
        target = root / "tests" / "fixture.py"
        target.parent.mkdir(parents=True)
        target.write_text("from unittest.mock import patch\n")
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = guard.main([str(target)])
    out = buf.getvalue()
    assert rc != 0
    assert f"{target}:1: forbidden mocking pattern (unittest.mock import)" in out
    assert "hint:" in out
    assert "when(" in out
    assert "mockito-allow" in out


# ── Walker (single on-disk integration test) ──────────────────────────────────


def test_only_walks_tests_dir_skips_src() -> None:
    """Walker only inspects files under ``tests/`` — ``src/`` is ignored."""
    with tempfile.TemporaryDirectory(dir="/tmp") as raw:
        root = Path(raw)
        offender = root / "src" / "x.py"
        offender.parent.mkdir(parents=True)
        offender.write_text("from unittest.mock import patch\n")
        rc = guard.main([str(root)])
    assert rc == 0


# ── Wiring (registration) ─────────────────────────────────────────────────────


def test_pre_commit_hook_registered() -> None:
    """`.pre-commit-config.yaml` has a ``check_mocking`` local hook."""
    repo_root = Path(__file__).resolve().parent.parent
    cfg_text = (repo_root / ".pre-commit-config.yaml").read_text()
    assert "id: check_mocking" in cfg_text
    assert "tools/checks.py check_mocking" in cfg_text


def test_registered_in_checks_runner() -> None:
    """``check_mocking`` is a peer of black/flake8/mypy/pyright in CHECKS."""
    repo_root = Path(__file__).resolve().parent.parent
    spec = importlib_util.spec_from_file_location(
        "_tools_checks", repo_root / "tools" / "checks.py"
    )
    assert spec is not None and spec.loader is not None
    checks_mod = importlib_util.module_from_spec(spec)
    spec.loader.exec_module(checks_mod)
    assert "check_mocking" in checks_mod.CHECKS
    assert callable(checks_mod.CHECKS["check_mocking"])

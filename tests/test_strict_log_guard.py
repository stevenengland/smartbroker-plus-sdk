"""Smoke tests for the session-scoped strict-log guard fixture.

The guard, installed in `tests/conftest.py`, fails the pytest session when
any test emits a record at WARNING or above that was not consumed via
`caplog.at_level(...)` or `caplog.records.clear()`. Tests carrying
``@pytest.mark.allow_logs`` are exempt.

These tests drive pytest in a subprocess against generated test files so
the host session is not contaminated by the guard's own failure paths.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import textwrap
from collections.abc import Generator
from pathlib import Path

import pytest


def _run_pytest(test_file: Path) -> subprocess.CompletedProcess[str]:
    """Run pytest in a subprocess against ``test_file`` only.

    Coverage and the project-wide conftest are disabled so the subprocess
    is hermetic and fast; the guard fixture under test is loaded by
    importing ``tests.conftest`` explicitly inside the generated file.
    """
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-p",
            "no:cacheprovider",
            "--no-header",
            "--no-cov",
            "-o",
            "addopts=",
            "-o",
            "norecursedirs=",
            "--rootdir",
            str(test_file.parent),
            str(test_file),
        ],
        capture_output=True,
        text=True,
        timeout=60,
        encoding="utf-8",
        errors="replace",
    )


_PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _conftest_shim() -> str:
    return textwrap.dedent(
        f"""
        # Re-export the strict-log guard from the project conftest.
        import sys
        sys.path.insert(0, {str(_PROJECT_ROOT)!r})
        from tests.conftest import (  # noqa: F401,E402
            pytest_configure,
            pytest_unconfigure,
            strict_log_guard,
        )
        """,
    ).strip()


@pytest.fixture
def sandbox_root() -> Generator[Path, None, None]:
    """A scratch dir outside the project tree so pytest won't auto-collect it.

    ``tmp_path`` lives under ``--basetemp=./tests/test_temp``, which is
    inside the rootdir; conftest/test files there would be discovered by
    the outer pytest run. Using a system tempdir keeps the sandbox
    invisible to the host session.
    """
    root = Path(tempfile.mkdtemp(prefix="strict_log_smoke_"))
    try:
        yield root
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _make_sandbox(sandbox_root: Path, test_body: str) -> Path:
    """Create an isolated pytest project that loads the strict-log guard."""
    sandbox = sandbox_root / "sandbox"
    sandbox.mkdir()
    (sandbox / "conftest.py").write_text(f"{_conftest_shim()}\n", encoding="utf-8")
    test_file = sandbox / "test_case.py"
    test_file.write_text(f"{textwrap.dedent(test_body).strip()}\n", encoding="utf-8")
    return test_file


def test_unasserted_warning_fails_session(sandbox_root: Path) -> None:
    test_file = _make_sandbox(
        sandbox_root,
        """
        import logging

        def test_emits_unasserted_warning():
            logging.getLogger("sample.unasserted").warning("leak %s", 42)
        """,
    )
    result = _run_pytest(test_file)
    assert result.returncode != 0, result.stdout + result.stderr
    combined = result.stdout + result.stderr
    assert "strict-log guard" in combined, combined
    assert "sample.unasserted" in combined, combined
    assert "WARNING" in combined, combined
    assert "leak 42" in combined, combined
    assert "test_case.py::test_emits_unasserted_warning" in combined, combined


def test_at_level_scope_passes(sandbox_root: Path) -> None:
    test_file = _make_sandbox(
        sandbox_root,
        """
        import logging
        import pytest

        def test_with_at_level(caplog: pytest.LogCaptureFixture) -> None:
            with caplog.at_level(logging.WARNING):
                logging.getLogger("sample.at_level").warning("explicit")
            assert any("explicit" in r.message for r in caplog.records)
        """,
    )
    result = _run_pytest(test_file)
    assert result.returncode == 0, result.stdout + result.stderr


def test_records_clear_passes(sandbox_root: Path) -> None:
    test_file = _make_sandbox(
        sandbox_root,
        """
        import logging
        import pytest

        def test_records_clear(caplog: pytest.LogCaptureFixture) -> None:
            logging.getLogger("sample.cleared").warning("transient")
            caplog.records.clear()
        """,
    )
    result = _run_pytest(test_file)
    assert result.returncode == 0, result.stdout + result.stderr


def test_allow_logs_marker_exempts(sandbox_root: Path) -> None:
    test_file = _make_sandbox(
        sandbox_root,
        """
        import logging
        import pytest

        @pytest.mark.allow_logs
        def test_emits_and_is_exempt():
            logging.getLogger("sample.exempt").warning("permitted")
        """,
    )
    result = _run_pytest(test_file)
    assert result.returncode == 0, result.stdout + result.stderr


def test_diagnostic_includes_nodeid_logger_level_message(sandbox_root: Path) -> None:
    test_file = _make_sandbox(
        sandbox_root,
        """
        import logging

        def test_emits_for_diagnostic():
            logging.getLogger("diag.logger").error("payload-marker")
        """,
    )
    result = _run_pytest(test_file)
    assert result.returncode != 0
    combined = result.stdout + result.stderr
    assert "test_case.py::test_emits_for_diagnostic" in combined, combined
    assert "diag.logger" in combined, combined
    assert "ERROR" in combined, combined
    assert "payload-marker" in combined, combined

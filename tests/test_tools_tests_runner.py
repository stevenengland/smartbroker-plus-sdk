import os
from importlib import util as importlib_util
from pathlib import Path

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
_SPEC = importlib_util.spec_from_file_location("tests_runner", _TOOLS_DIR / "tests.py")
assert _SPEC and _SPEC.loader
_MODULE = importlib_util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MODULE)

_build_marker_args = _MODULE._build_marker_args
_extract_no_cov = _MODULE._extract_no_cov


class TestExtractNoCov:
    def test_removes_flag_and_returns_true(self):
        argv = ["--no-cov", "--verbose"]
        result = _extract_no_cov(argv)

        assert result is True
        assert "--no-cov" not in argv

    def test_returns_false_when_absent(self):
        argv = ["--verbose"]
        result = _extract_no_cov(argv)

        assert result is False
        assert argv == ["--verbose"]


class TestBuildMarkerArgsDefault:
    def test_excludes_e2e(self):
        argv: list[str] = []
        result = _build_marker_args(argv)

        assert result == ["-m", "not e2e"]
        assert "E2E_COLLECT" not in os.environ

    def test_default_with_no_cov_appends_flag(self):
        argv = ["--no-cov"]
        result = _build_marker_args(argv)

        assert result == ["-m", "not e2e", "--no-cov"]


class TestBuildMarkerArgsE2e:
    def test_forces_no_cov_and_sets_env(self):
        argv = ["--e2e"]
        result = _build_marker_args(argv)

        assert result == ["-m", "e2e", "--no-cov"]
        assert os.environ.get("E2E_COLLECT") == "1"
        assert "--e2e" not in argv


class TestBuildMarkerArgsAll:
    def test_runs_all_with_coverage(self):
        argv = ["--all"]
        result = _build_marker_args(argv)

        assert result == ["-m", "e2e or not e2e"]
        assert os.environ.get("E2E_COLLECT") == "1"
        assert "--all" not in argv

    def test_all_with_no_cov_disables_coverage(self):
        argv = ["--all", "--no-cov"]
        result = _build_marker_args(argv)

        assert result == ["-m", "e2e or not e2e", "--no-cov"]
        assert os.environ.get("E2E_COLLECT") == "1"

    def test_all_and_e2e_mutually_exclusive(self):
        argv = ["--all", "--e2e"]
        with pytest.raises(SystemExit) as exc_info:
            _build_marker_args(argv)

        assert exc_info.value.code == 2

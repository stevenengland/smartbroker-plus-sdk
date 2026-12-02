"""Architecture invariant: the repository's three commit-hook guards hold over the tree.

``check-mockito``, ``check-no-basic-config`` and ``check-no-private-import``
come from sten-precommit-hooks and run only on ``git commit``. A commit made
where the hooks were not installed lands unchecked, and nothing in the suite
noticed. This sweep applies the same rules to every tracked file the hooks
would scan, so the unit suite fails as well.

This module is a hand-kept mirror of the hook package at the ``rev`` pinned
in ``.pre-commit-config.yaml``, not the hooks themselves: the rules are copied
from that release and a moved ``rev`` fails the suite until they are re-read.
It reads lines rather than walking the syntax tree because the hooks do: a
call spelled inside a child-process script string counts, and an allow marker
counts only on the line the hook reads. The private-import allowances are read
from the hook's own arguments, so they stay in one place.

Where it departs from the hook it is deliberately stricter, so drift fails
loudly instead of passing silently. It ignores a ``files:`` override in the
configuration and scans the hook's own default roots. It reads only the
single-token ``--allow=X`` form, so an allowance written as ``--allow X``
does not count. It matches ``src`` and ``tools`` path segments on the
repository-relative path, where the hook matches the resolved absolute path.

Running the hook package's own code over the tracked files is the intended
replacement for this mirror. ``detect-secrets`` stays a hook only: its verdict
depends on its plugin set and the audited baseline.
"""

import functools
import pathlib
import re
from typing import Any, Callable, Optional

import pytest
import yaml

from tests.architecture._tracked_files import tracked_python_files

_ROOT = pathlib.Path(__file__).parents[2]
_HOOK_CONFIG = _ROOT / ".pre-commit-config.yaml"
_HOOK_REPO = "https://github.com/stevenengland/sten-precommit-hooks"
_MIRRORED_REV = "v0.3.0"

_MOCKING = (
    (re.compile(r"^\s*from\s+unittest\.mock\b"), "unittest.mock import"),
    (re.compile(r"^\s*import\s+unittest\.mock\b"), "unittest.mock import"),
    (re.compile(r"^\s*from\s+unittest\s+import\s+.*\bmock\b"), "unittest.mock import"),
    (re.compile(r"^\s*from\s+mock\b"), "mock import"),
    (re.compile(r"^\s*import\s+mock\b"), "mock import"),
    (re.compile(r"\bmonkeypatch\.setattr\s*\("), "monkeypatch.setattr"),
)
_MOCKITO_ALLOW = re.compile(r"#\s*mockito-allow:\s*\S")
_BASIC_CONFIG = re.compile(r"(?<!#)\blogging\.basicConfig\s*\(")
_BASIC_CONFIG_ALLOW = re.compile(r"#\s*basicconfig-allow:\s*\S")
_FROM_IMPORT = re.compile(r"^\s*from\s+([a-zA-Z_]\w*(?:\.\w+)*)\s+import\b")
_BARE_IMPORT = re.compile(r"^\s*import\s+([a-zA-Z_]\w*(?:\.\w+)*)")
_PRIVATE_IMPORT_ALLOW = re.compile(r"#\s*private-import-allow:\s*\S")

Scan = Callable[[str], list[tuple[int, str]]]
PathScan = Callable[[str, str], list[tuple[int, str]]]


def _strip_comment(line: str) -> str:
    """``line`` without its trailing comment; a ``#`` inside quotes stays."""
    quote = ""
    index = 0
    while index < len(line):
        char = line[index]
        if quote:
            if char == "\\":
                index += 2
                continue
            if char == quote:
                quote = ""
        elif char in {"'", '"'}:
            quote = char
        elif char == "#":
            return line[:index]
        index += 1
    return line


def _scan_mocking(text: str) -> list[tuple[int, str]]:
    hits = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        code = _strip_comment(line)
        found = next((what for regex, what in _MOCKING if regex.search(code)), None)
        if found and not _MOCKITO_ALLOW.search(line):
            hits.append((lineno, found))
    return hits


def _scan_basic_config(text: str) -> list[tuple[int, str]]:
    return [
        (lineno, "logging.basicConfig")
        for lineno, line in enumerate(text.splitlines(), start=1)
        if _BASIC_CONFIG.search(_strip_comment(line))
        and not _BASIC_CONFIG_ALLOW.search(line)
    ]


def _private_segment(module: str) -> Optional[str]:
    return next(
        (
            segment
            for segment in module.split(".")
            if segment.startswith("_") and not segment.startswith("__")
        ),
        None,
    )


def _is_allowed(module: str, prefixes: tuple[str, ...]) -> bool:
    return any(
        module == prefix or module.startswith(f"{prefix}.") for prefix in prefixes
    )


def _scan_private_imports(text: str, allowed: tuple[str, ...]) -> list[tuple[int, str]]:
    hits = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        code = _strip_comment(line)
        match = _FROM_IMPORT.match(code) or _BARE_IMPORT.match(code)
        if match is None or _is_allowed(match.group(1), allowed):
            continue
        private = _private_segment(match.group(1))
        if private and not _PRIVATE_IMPORT_ALLOW.search(line):
            hits.append((lineno, f"private module: {private}"))
    return hits


@functools.cache
def _glob_regex(glob: str) -> re.Pattern[str]:
    """The hook's path glob: ``**`` spans segments, ``*`` and ``?`` stay in one."""
    parts = ["^"]
    index = 0
    while index < len(glob):
        if glob.startswith("**", index):
            parts.append(".*")
            index += 2
            if glob.startswith("/", index):
                index += 1
        elif glob[index] == "*":
            parts.append("[^/]*")
            index += 1
        elif glob[index] == "?":
            parts.append("[^/]")
            index += 1
        else:
            parts.append(re.escape(glob[index]))
            index += 1
    parts.append("$")
    return re.compile("".join(parts))


def _sten_hooks() -> tuple[str, dict[str, Any]]:
    config = yaml.safe_load(_HOOK_CONFIG.read_text(encoding="utf-8"))
    repo = next(repo for repo in config["repos"] if repo["repo"] == _HOOK_REPO)
    return repo["rev"], {hook["id"]: hook for hook in repo["hooks"]}


@functools.cache
def _private_import_allowances() -> tuple[tuple[str, ...], tuple[tuple[str, str], ...]]:
    """The ``--allow`` prefixes for ``src/`` and the test globs, as configured."""
    args = [str(arg) for arg in _sten_hooks()[1]["check-no-private-import"]["args"]]
    in_src = tuple(arg.partition("=")[2] for arg in args if arg.startswith("--allow="))
    in_tests = [
        arg.partition("=")[2].split(":", 1)
        for arg in args
        if arg.startswith("--allow-in-tests=")
    ]
    return in_src, tuple((glob, prefix) for glob, prefix in in_tests)


def _violations(paths: list[str], scan: PathScan) -> list[str]:
    assert paths, "the sweep listed no tracked file, so it would pass vacuously"
    return [
        f"{path}:{lineno}: {what}"
        for path in paths
        for lineno, what in scan(path, (_ROOT / path).read_text(encoding="utf-8"))
    ]


def _allowed_for(path: str) -> tuple[str, ...]:
    in_src, in_tests = _private_import_allowances()
    if path.startswith("src/"):
        return in_src
    return tuple(prefix for glob, prefix in in_tests if _glob_regex(glob).match(path))


def test_the_rules_mirror_the_pinned_hook_release() -> None:
    rev, hooks = _sten_hooks()

    assert rev == _MIRRORED_REV, (
        f"sten-precommit-hooks moved to {rev}: re-read its guards and update the"
        " rules in this module before bumping the mirrored release"
    )
    assert {"check-mockito", "check-no-basic-config", "check-no-private-import"} <= set(
        hooks
    )


def test_tests_mock_only_with_mockito() -> None:
    violations = _violations(
        tracked_python_files("tests"), lambda _, text: _scan_mocking(text)
    )

    assert not violations, (
        "Use when(...) from mockito, or add `# mockito-allow: <reason>`: "
        f"{violations}"
    )


def test_no_library_or_test_code_configures_the_root_logger() -> None:
    paths = [
        path
        for path in tracked_python_files("src", "tests")
        if "tools" not in pathlib.PurePosixPath(path).parts
    ]

    violations = _violations(paths, lambda _, text: _scan_basic_config(text))

    assert not violations, (
        "Let pytest own log capture, or configure a handler explicitly: "
        f"{violations}"
    )


def test_private_modules_are_imported_only_where_allowed() -> None:
    violations = _violations(
        tracked_python_files("src", "tests"),
        lambda path, text: _scan_private_imports(text, _allowed_for(path)),
    )

    assert not violations, (
        "Import from the public API, or add `# private-import-allow: <reason>`: "
        f"{violations}"
    )


@pytest.mark.parametrize(
    ("scan", "flagged", "allowed", "label"),
    [
        (
            _scan_mocking,
            '    monkeypatch.setattr(os, "replace", fake)',  # mockito-allow: guard input, not a patch
            '    monkeypatch.setattr(os, "replace", fake)  # mockito-allow: why',
            "monkeypatch.setattr",
        ),
        (
            _scan_mocking,
            "from unittest import mock",
            "from unittest import mock  # mockito-allow: why",
            "unittest.mock import",
        ),
        (
            _scan_basic_config,
            "logging.basicConfig(level=logging.WARNING)",  # basicconfig-allow: guard input, not a call
            "logging.basicConfig()  # basicconfig-allow: why",
            "logging.basicConfig",
        ),
        (
            lambda text: _scan_private_imports(text, ()),
            "from smartbroker_plus_sdk._cli._app import app",
            "from smartbroker_plus_sdk._cli import (  # private-import-allow: why",
            "private module: _cli",
        ),
    ],
    ids=["monkeypatch", "unittest-mock", "basic-config", "private-import"],
)
def test_each_rule_flags_its_pattern_unless_the_line_carries_a_reason(
    scan: Scan, flagged: str, allowed: str, label: str
) -> None:
    assert scan(f"x = 1\n{flagged}\n") == [(2, label)]
    assert scan(allowed) == []
    assert scan(allowed.replace(": why", ":  ")) != []


def test_a_rule_reads_code_not_comments() -> None:
    patch = (
        "# monkeypatch.setattr(m, 'a', f)"  # mockito-allow: guard input, not a patch
    )
    call = (
        "x = 1  # logging.basicConfig()"  # basicconfig-allow: guard input, not a call
    )

    assert _scan_mocking(patch) == []
    assert _scan_basic_config(call) == []
    assert _scan_private_imports("# from pkg._private import x\n", ()) == []


def test_a_call_inside_a_child_process_script_string_counts() -> None:
    script = '_CHILD = """\nimport logging\nlogging.basicConfig(level=10)\n"""\n'

    assert _scan_basic_config(script) == [(3, "logging.basicConfig")]


def test_an_allowance_applies_only_under_its_glob() -> None:
    allowed = ("smartbroker_plus_sdk._exceptions",)
    line = "from smartbroker_plus_sdk._exceptions import X\n"

    assert _scan_private_imports(line, allowed) == []
    assert _scan_private_imports(line, ()) == [(1, "private module: _exceptions")]
    assert _glob_regex("tests/architecture/**").match("tests/architecture/a/b.py")
    assert not _glob_regex("tests/architecture/**").match("tests/cli/b.py")
    assert _allowed_for("tests/cli/test_x.py") == ("tests",)

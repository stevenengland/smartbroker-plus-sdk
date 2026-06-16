"""Tests for tools/unasync.py — the async->sync twin generator.

Exercises the pure render function, the check/write loop in isolation
(``tmp_path``), and the CLI return codes (``--check``).
"""

from __future__ import annotations

import pathlib
import subprocess
import sys

import pytest

from tools import unasync

TOOLS_DIR = pathlib.Path(__file__).resolve().parents[2] / "tools"


def test_render_sync_reaches_third_party_unasync_under_script_path() -> None:
    # given the script-dir-on-path layout that `python tools/unasync.py`
    # creates, which would otherwise shadow the `unasync` package with the
    # tool module itself
    driver = (
        "import runpy, sys, pathlib; tools = sys.argv[1]; "
        "sys.path.insert(0, tools); "
        "ns = runpy.run_path(str(pathlib.Path(tools, 'unasync.py')), run_name='probe'); "
        "out = ns['render_sync']('async def f():\\n    await g()\\n', 's_async.py'); "
        "print('OK' if 'def f():' in out and 'await' not in out else 'BAD')"
    )
    # when
    result = subprocess.run(
        [sys.executable, "-c", driver, str(TOOLS_DIR)],
        capture_output=True,
        text=True,
        check=False,
    )
    # then the real package is used and the transform succeeds
    assert result.returncode == 0, result.stderr
    assert "OK" in result.stdout


def test_render_sync_prepends_header_and_transforms() -> None:
    # given
    async_text = "async def f():\n    await g()\n"
    # when
    rendered = unasync.render_sync(async_text, "_x_async.py")
    # then
    assert rendered == (
        "# GENERATED FROM _x_async.py — DO NOT EDIT.\n"
        "# Run `python tools/unasync.py` to regenerate after editing the source.\n"
        "def f():\n    g()\n"
    )


def test_check_passes_when_twin_current(tmp_path: pathlib.Path) -> None:
    # given a source and its already-current generated twin
    async_rel, sync_rel = "_x_async.py", "_x.py"
    (tmp_path / async_rel).write_text(
        "async def f():\n    await g()\n", encoding="utf-8"
    )
    rendered = unasync.render_sync(
        (tmp_path / async_rel).read_text(encoding="utf-8"), "_x_async.py"
    )
    (tmp_path / sync_rel).write_text(rendered, encoding="utf-8", newline="\n")
    # when
    stale = unasync.regenerate([(async_rel, sync_rel)], tmp_path, check=True)
    # then
    assert stale == []


def test_check_flags_stale_twin_by_name(tmp_path: pathlib.Path) -> None:
    # given a source whose committed twin is out of date
    async_rel, sync_rel = "_x_async.py", "_x.py"
    (tmp_path / async_rel).write_text(
        "async def f():\n    await g()\n", encoding="utf-8"
    )
    (tmp_path / sync_rel).write_text("# stale\n", encoding="utf-8")
    # when
    stale = unasync.regenerate([(async_rel, sync_rel)], tmp_path, check=True)
    # then
    assert stale == [sync_rel]


def test_main_check_returns_codes(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # given a registered pair and a stale committed twin
    async_rel, sync_rel = "_x_async.py", "_x.py"
    (tmp_path / async_rel).write_text(
        "async def f():\n    await g()\n", encoding="utf-8"
    )
    (tmp_path / sync_rel).write_text("# stale\n", encoding="utf-8")
    pairs = [(async_rel, sync_rel)]
    monkeypatch.setattr(unasync, "PAIRS", pairs)  # mockito-allow: module attr
    monkeypatch.setattr(unasync, "REPO_ROOT", tmp_path)  # mockito-allow: module attr
    # when / then — stale twin fails the check
    assert unasync.main(["--check"]) == 1
    # and once written, the check passes
    unasync.main([])
    assert unasync.main(["--check"]) == 0

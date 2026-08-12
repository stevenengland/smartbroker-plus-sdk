"""The unit tier must never resolve the developer's real token cache.

A test that drives a real CLI code path can persist a session on its way
out. Without isolation that write lands in the same store
``sbplus auth login`` uses, so a test run can overwrite a live credential.
"""

from __future__ import annotations

import os
from pathlib import Path

from smartbroker_plus_sdk import resolve_cache_dir

_CACHE_SUBDIR = "smartbroker-plus"


def _real_user_cache_dirs() -> set[Path]:
    """Return the locations the SDK would use outside a test run."""
    candidates = {Path.home() / ".cache" / _CACHE_SUBDIR}
    xdg = os.environ.get("XDG_CACHE_HOME")
    if xdg:
        candidates.add(Path(xdg) / _CACHE_SUBDIR)
    return candidates


def test_unit_tests_never_resolve_the_real_user_cache() -> None:
    assert resolve_cache_dir() not in _real_user_cache_dirs()

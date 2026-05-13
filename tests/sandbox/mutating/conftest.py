"""Pytest hooks scoped to the mutating sandbox tier.

The only responsibility today is deselecting parametrized test items
that pytest emits as ``[NOTSET]`` placeholders when a test module's
:func:`pytest_generate_tests` calls :meth:`metafunc.parametrize` with
an empty ``argvalues``. The MARKET tracer relies on this to satisfy
AC7 — empty live-discovery output must collect zero ``test_modify``
cases instead of leaking a stray placeholder.
"""

from __future__ import annotations

import pytest


def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    """Drop ``[NOTSET]`` placeholders left by empty ``parametrize`` calls."""
    deselected = [item for item in items if "[NOTSET]" in item.nodeid]
    if not deselected:
        return
    kept = [item for item in items if "[NOTSET]" not in item.nodeid]
    config.hook.pytest_deselected(items=deselected)
    items.clear()
    items.extend(kept)

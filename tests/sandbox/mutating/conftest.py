"""Pytest hooks and fixtures scoped to the mutating sandbox tier.

Two responsibilities. The first is deselecting parametrized test items
that pytest emits as ``[NOTSET]`` placeholders when a test module's
:func:`pytest_generate_tests` calls :meth:`metafunc.parametrize` with
an empty ``argvalues``. The MARKET tracer relies on this so that
empty live-discovery output collects zero ``test_modify`` cases
instead of leaking a stray placeholder.

The second is :func:`run_nudge`, which stamps this run's discriminator
onto a descriptor before it is placed, so no two runs submit an order
the vendor's duplicate guard sees as a repeat.
"""

from __future__ import annotations

from typing import Any

import pytest

from ._run_nudge import RunNudger, stamp_descriptor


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


@pytest.fixture
def run_nudge(request: pytest.FixtureRequest, sandbox_run_id: str) -> RunNudger:
    """Return a stamp that makes a descriptor's payload unique to this run.

    The node id is the placement site, which is what keeps two tests
    sharing one descriptor from submitting the same order. It is
    deliberately the only site component: the bracket's opening BUY,
    resting leg and closing SELL all read ``descriptor.units`` from the
    single stamped instance, and that is what keeps the tier net-zero.

    Args:
        request: Fixture request, read for the running node's id.
        sandbox_run_id: The session run id, honoured verbatim.

    Returns:
        A callable taking a descriptor and returning a stamped copy.
    """

    def _stamp(descriptor: Any) -> Any:
        return stamp_descriptor(
            descriptor,
            run_id=sandbox_run_id,
            site=request.node.nodeid,
        )

    return _stamp

"""Architecture invariant: the retired production host is never named again.

Production was once assumed to be the sandbox PaaS host with its
environment segment swapped, and every production code path 404'd because
of it. A partial revert — one constant restored, one test expectation left
behind — would put that host back without failing any endpoint assertion,
so the whole tree is scanned for it instead.

The needle is assembled from segments so that this guard does not match
itself.
"""

import pathlib

_ROOT = pathlib.Path(__file__).parents[2]
_SCANNED = ("src", "tests")
_RETIRED_HOST = ".".join(("prod", "paas", "winning", "wocio", "de"))


def _python_sources() -> list[pathlib.Path]:
    found: list[pathlib.Path] = []
    for directory in _SCANNED:
        found.extend(sorted((_ROOT / directory).rglob("*.py")))
    return found


def _offenders() -> list[str]:
    return [
        str(path.relative_to(_ROOT))
        for path in _python_sources()
        if _RETIRED_HOST in path.read_text(encoding="utf-8")
    ]


def test_no_source_or_test_file_names_the_retired_production_host() -> None:
    offenders = _offenders()
    assert not offenders, (
        f"the retired production host {_RETIRED_HOST!r} is named in: {offenders}. "
        "Production resolves to secure.smartbrokerplus.de and "
        "api.smartbrokerplus.de; see the per-environment declarations in "
        "_auth/_environments.py"
    )


def test_the_guard_detects_the_retired_host() -> None:
    """A guard that cannot fail is not a guard."""
    assert _RETIRED_HOST in f"https://api.{_RETIRED_HOST}"

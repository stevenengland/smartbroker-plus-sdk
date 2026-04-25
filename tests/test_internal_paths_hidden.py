"""Walking invariant: every top-level entry in the package must be on the
allow-list or start with an underscore, enforcing the public-surface invariant.
"""

import importlib.resources

_ALLOWED = {
    "__init__.py",
    "exceptions.py",
    "py.typed",
    "__main__.py",
    # Curated public type-only sub-namespaces (see Architecture Rules in CLAUDE.md)
    "trading",
    "market",
    "account",
}


def test_all_package_entries_are_prefixed_or_allowed() -> None:
    pkg = importlib.resources.files("smartbroker_plus_sdk")
    violations = [
        entry.name
        for entry in pkg.iterdir()
        if entry.name not in _ALLOWED and not entry.name.startswith("_")
    ]
    assert violations == [], f"Unprefixed public entries found: {violations}"

"""Static guard: every `_resolve_endpoints_or_raise` callsite passes `credential`.

The resolver crashes the CLI with `BadParameter("No environment configured…")`
whenever it falls through to its terminal branch because no credential was
threaded in. Issue #435 retired the `Optional[Credential]` default to make
that impossible at the type level; this test backstops the contract for
future helpers that might silently re-introduce a zero-arg call.

An AST walk is used in preference to a strict grep so that positional
calls (`_resolve_endpoints_or_raise(ctx, credential)`) are accepted on
equal terms with keyword calls (`_resolve_endpoints_or_raise(ctx, credential=…)`).
"""

from __future__ import annotations

import ast
from pathlib import Path

import smartbroker_plus_sdk

_TARGET = "_resolve_endpoints_or_raise"
_SRC_ROOT = Path(smartbroker_plus_sdk.__file__).parent
_DEFINING_MODULE = _SRC_ROOT / "_cli" / "_client_factory.py"


def _callee_name(node: ast.Call) -> str | None:
    func = node.func
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return None


def _calls_in(path: Path) -> list[ast.Call]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and _callee_name(node) == _TARGET
    ]


def _iter_callsites() -> list[tuple[Path, int, ast.Call]]:
    """Return every `Call` node in `src/` whose callee resolves to `_TARGET`.

    Includes both `_resolve_endpoints_or_raise(...)` and any
    attribute-style `something._resolve_endpoints_or_raise(...)` form
    (e.g. `_factory._resolve_endpoints_or_raise(...)`).
    """
    return [
        (path, call.lineno, call)
        for path in _SRC_ROOT.rglob("*.py")
        for call in _calls_in(path)
    ]


def _has_credential_argument(call: ast.Call) -> bool:
    if len(call.args) >= 2:
        return True
    return any(kw.arg == "credential" for kw in call.keywords)


def test_every_callsite_passes_credential() -> None:
    callsites = [
        (path, lineno, call)
        for path, lineno, call in _iter_callsites()
        if path != _DEFINING_MODULE or not _is_definition_callsite(call)
    ]
    assert callsites, "expected at least one _resolve_endpoints_or_raise callsite"
    missing = [
        f"{path}:{lineno}"
        for path, lineno, call in callsites
        if not _has_credential_argument(call)
    ]
    assert not missing, (
        "found _resolve_endpoints_or_raise callsites missing a `credential` "
        f"argument: {missing}"
    )


def _is_definition_callsite(call: ast.Call) -> bool:
    """Filter out the `def _resolve_endpoints_or_raise(...)` line itself.

    `ast.Call` only matches invocations, so this is defence-in-depth: any
    future shape where the definition's signature accidentally parses as
    a `Call` is rejected from the inventory.
    """
    func = call.func
    return isinstance(func, ast.Name) and func.id == _TARGET and not call.args

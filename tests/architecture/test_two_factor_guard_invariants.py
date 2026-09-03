"""Architecture invariants for the 2FA-guarded request primitive (issue #63)."""

# Exercises internal source paths; retains internal imports per public-surface exception rule (see issue #45).

import ast
import pathlib

from tests.architecture._ast_support import (  # private-import-allow: test-suite-internal helper
    parse_module,
)

_SRC_ROOT = pathlib.Path(__file__).parents[2] / "src"
_PKG = _SRC_ROOT / "smartbroker_plus_sdk"

_DELETED_SYMBOLS = frozenset(
    {
        "_require_two_fa_token",
        "_require_two_fa_token_async",
        "_TWO_FA_HEADER",
        "_TWO_FA_REQUIRED_MSG",
        "_AsyncTokenSource",
    }
)

_RESOURCE_FILES = [
    "_resources/_orders.py",
    "_resources/_order_modifications.py",
]

_GUARD_MODULE = "_transport/_two_factor_guard.py"


def _parse(rel: str) -> ast.Module:
    return parse_module(_PKG / rel)


def _function_names(tree: ast.AST) -> list[str]:
    return [
        node.name
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]


def _class_names(tree: ast.AST) -> list[str]:
    return [node.name for node in ast.walk(tree) if isinstance(node, ast.ClassDef)]


def _plain_assign_names(tree: ast.AST) -> list[str]:
    return [
        target.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        for target in node.targets
        if isinstance(target, ast.Name)
    ]


def _ann_assign_names(tree: ast.AST) -> list[str]:
    return [
        node.target.id
        for node in ast.walk(tree)
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)
    ]


def _assignment_targets(tree: ast.AST) -> list[str]:
    return _plain_assign_names(tree) + _ann_assign_names(tree)


def _collect_imports(tree: ast.AST) -> list[str]:
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        if isinstance(node, ast.ImportFrom) and node.module:
            names.append(node.module)
    return names


class TestGuardFileExists:
    def test_two_factor_guard_module_exists(self) -> None:
        assert (_PKG / _GUARD_MODULE).exists(), f"Guard module missing: {_GUARD_MODULE}"

    def test_guard_module_defines_sync_and_async_classes(self) -> None:
        tree = _parse(_GUARD_MODULE)
        names = _class_names(tree)
        assert "TwoFactorGuardedHttpTransport" in names
        assert "AsyncTwoFactorGuardedHttpTransport" in names


class TestOldPlumbingRemoved:
    """Old 2FA plumbing symbols must no longer exist in resource files."""

    def test_no_deleted_symbols_in_resource_files(self) -> None:
        violations: list[str] = []
        for rel in _RESOURCE_FILES:
            tree = _parse(rel)
            defined = (
                set(_function_names(tree))
                | set(_class_names(tree))
                | set(_assignment_targets(tree))
            )
            for symbol in _DELETED_SYMBOLS:
                if symbol in defined:
                    violations.append(f"{rel}: defines '{symbol}'")
        assert not violations, "\n".join(
            ["Old 2FA plumbing symbols still present:", *violations]
        )


class TestResourcesImportGuard:
    """Resource files must import from the guard module, not old 2FA paths."""

    def test_resources_import_two_factor_guard(self) -> None:
        for rel in _RESOURCE_FILES:
            tree = _parse(rel)
            imports = _collect_imports(tree)
            assert any(
                "_two_factor_guard" in imp for imp in imports
            ), f"{rel}: does not import from _two_factor_guard"

    def test_resources_do_not_import_old_two_factor_client(self) -> None:
        violations: list[str] = []
        for rel in _RESOURCE_FILES:
            tree = _parse(rel)
            for imp in _collect_imports(tree):
                if imp.endswith("._two_factor") or imp == "_auth._two_factor":
                    violations.append(f"{rel}: still imports from {imp}")
        assert not violations, "\n".join(violations)

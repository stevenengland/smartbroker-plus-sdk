"""Architecture invariants for the transport layer unification (issue #64)."""

# Exercises internal source paths; retains internal imports per public-surface exception rule (see issue #45).

import ast
import pathlib

from tests.architecture._ast_support import (  # private-import-allow: test-suite-internal helper
    parse_module,
)

_SRC_ROOT = pathlib.Path(__file__).parents[2] / "src"

_DELETED_MODULES = [
    "_transport/_http_client.py",
    "_transport/_bearer_http_client.py",
]

_FORBIDDEN_IMPORT_MODULES = {
    "smartbroker_plus_sdk._transport._http_client",
    "smartbroker_plus_sdk._transport._bearer_http_client",
}

_DELETED_CLASS_NAMES = frozenset(
    {
        "HttpClient",
        "AsyncHttpClient",
        "BearerHttpClient",
        "AsyncBearerHttpClient",
        "RetryHttpClient",
        "AsyncRetryHttpClient",
    }
)


def _iter_python_files() -> list[pathlib.Path]:
    return list(_SRC_ROOT.rglob("*.py"))


def _names_from_node(node: ast.AST) -> list[str]:
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if isinstance(node, ast.ImportFrom) and node.module:
        return [node.module]
    return []


def _collect_imports(tree: ast.AST) -> list[str]:
    return [name for node in ast.walk(tree) for name in _names_from_node(node)]


def _collect_class_names(tree: ast.AST) -> list[str]:
    return [node.name for node in ast.walk(tree) if isinstance(node, ast.ClassDef)]


class TestDeletedFilesRemoved:
    def test_old_http_client_file_does_not_exist(self) -> None:
        pkg = _SRC_ROOT / "smartbroker_plus_sdk"
        for rel in _DELETED_MODULES:
            assert not (pkg / rel).exists(), f"File should have been deleted: {rel}"


class TestNoImportsFromDeletedModules:
    def test_src_does_not_import_old_transport_modules(self) -> None:
        violations: list[str] = []
        for py_file in _iter_python_files():
            try:
                tree = parse_module(py_file)
            except SyntaxError:
                continue
            for module in _collect_imports(tree):
                if module in _FORBIDDEN_IMPORT_MODULES:
                    violations.append(f"{py_file}: imports {module}")
        assert not violations, "\n".join(
            ["Found imports from deleted transport modules:", *violations],
        )


class TestNoDeletedSymbols:
    def test_no_stale_class_aliases(self) -> None:
        violations: list[str] = []
        for py_file in _iter_python_files():
            try:
                tree = parse_module(py_file)
            except SyntaxError:
                continue
            for name in _collect_class_names(tree):
                if name in _DELETED_CLASS_NAMES:
                    violations.append(f"{py_file}: defines class '{name}'")
        assert not violations, "\n".join(
            ["Found stale deleted class names:", *violations]
        )

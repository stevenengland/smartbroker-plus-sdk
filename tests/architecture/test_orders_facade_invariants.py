"""Architecture invariants for the unified Orders facade (issue #66)."""

# Exercises internal source paths; retains internal imports per public-surface exception rule (see issue #45).

import ast
import pathlib

from tests.architecture._ast_support import (  # private-import-allow: test-suite-internal helper
    parse_module,
)

_SRC_ROOT = pathlib.Path(__file__).parents[2] / "src"
_PKG = _SRC_ROOT / "smartbroker_plus_sdk"

_ORDERS_MODULE = "_resources/_orders.py"
_ORDERS_ASYNC_MODULE = "_resources/_orders_async.py"
_REQUESTS_MODULE = "_resources/_orders_requests.py"

_DELETED_FILES = [
    "_resources/_orders_v2.py",
    "_resources/_orders_common.py",
]

_FACADE_METHODS = frozenset(
    {
        "list",
        "get",
        "calculate",
        "calculate_realtime",
        "place",
        "place_realtime",
        "cancel",
    }
)

_DELETED_METHODS = frozenset(
    {
        "get_open_orders",
        "get_executed_orders",
        "get_open_and_executed_orders",
        "get_open_orders_for_account",
        "get_executed_orders_for_account",
        "get_open_and_executed_orders_for_account",
        "get_order",
        "get_order_for_account",
        "calculate_order",
        "calculate_realtime_order",
        "create_basic_order",
        "create_realtime_order",
        "cancel_order",
    }
)


def _parse(rel: str) -> ast.Module:
    return parse_module(_PKG / rel)


def _method_names_in_class(tree: ast.AST, class_name: str) -> set[str]:
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            return {
                n.name
                for n in ast.walk(node)
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
            }
    return set()


def _class_names(tree: ast.AST) -> list[str]:
    return [node.name for node in ast.walk(tree) if isinstance(node, ast.ClassDef)]


def _collect_imports(tree: ast.AST) -> list[str]:
    """Return all imported module paths and qualified names."""
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        if isinstance(node, ast.ImportFrom) and node.module:
            names.append(node.module)
            for alias in node.names:
                names.append(f"{node.module}.{alias.name}")
    return names


class TestDeletedFilesAbsent:
    """Old module files must not exist after the consolidation."""

    def test_orders_v2_deleted(self) -> None:
        assert not (_PKG / "_resources/_orders_v2.py").exists()

    def test_orders_common_deleted(self) -> None:
        assert not (_PKG / "_resources/_orders_common.py").exists()


class TestFacadeClassesExist:
    """Orders lives in _orders.py; AsyncOrders in its _orders_async.py source."""

    def test_orders_class_present(self) -> None:
        tree = _parse(_ORDERS_MODULE)
        assert "Orders" in _class_names(tree)

    def test_async_orders_class_present(self) -> None:
        tree = _parse(_ORDERS_ASYNC_MODULE)
        assert "AsyncOrders" in _class_names(tree)


class TestFacadeMethodsPresent:
    """Both Orders and AsyncOrders must expose all 7 facade methods."""

    def test_sync_orders_has_all_facade_methods(self) -> None:
        tree = _parse(_ORDERS_MODULE)
        methods = _method_names_in_class(tree, "Orders")
        missing = _FACADE_METHODS - methods
        assert not missing, f"Orders missing facade methods: {missing}"

    def test_async_orders_has_all_facade_methods(self) -> None:
        tree = _parse(_ORDERS_ASYNC_MODULE)
        methods = _method_names_in_class(tree, "AsyncOrders")
        missing = _FACADE_METHODS - methods
        assert not missing, f"AsyncOrders missing facade methods: {missing}"


class TestDeletedMethodsAbsent:
    """Old god-module methods must not exist in either class."""

    def test_sync_orders_has_no_deleted_methods(self) -> None:
        tree = _parse(_ORDERS_MODULE)
        methods = _method_names_in_class(tree, "Orders")
        present = _DELETED_METHODS & methods
        assert not present, f"Orders still has old methods: {present}"

    def test_async_orders_has_no_deleted_methods(self) -> None:
        tree = _parse(_ORDERS_ASYNC_MODULE)
        methods = _method_names_in_class(tree, "AsyncOrders")
        present = _DELETED_METHODS & methods
        assert not present, f"AsyncOrders still has old methods: {present}"


class TestOrdersImportsRequestsModule:
    """_orders.py must delegate to _orders_requests, not inline path/body logic."""

    def test_imports_orders_requests(self) -> None:
        tree = _parse(_ORDERS_MODULE)
        imports = _collect_imports(tree)
        assert any(
            "_orders_requests" in imp for imp in imports
        ), "_orders.py does not import _orders_requests"

    def test_does_not_import_orders_v2(self) -> None:
        tree = _parse(_ORDERS_MODULE)
        imports = _collect_imports(tree)
        assert not any(
            "_orders_v2" in imp for imp in imports
        ), "_orders.py still imports _orders_v2"

    def test_does_not_import_orders_common(self) -> None:
        tree = _parse(_ORDERS_MODULE)
        imports = _collect_imports(tree)
        assert not any(
            "_orders_common" in imp for imp in imports
        ), "_orders.py still imports _orders_common"


class TestRequestsModuleExists:
    """_orders_requests.py must exist and expose key helpers."""

    def test_requests_module_exists(self) -> None:
        assert (_PKG / _REQUESTS_MODULE).exists()

    def test_requests_module_defines_order_list_filters(self) -> None:
        tree = _parse(_REQUESTS_MODULE)
        classes = _class_names(tree)
        assert "OrderListFilters" in classes

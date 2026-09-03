"""Architecture invariants for the CLI ListView migration (issue #67)."""

# Exercises internal source paths; retains internal imports per public-surface exception rule (see issue #45).

import ast
import pathlib

from tests.architecture._ast_support import (  # private-import-allow: test-suite-internal helper
    parse_module,
)

_CLI_PKG = pathlib.Path(__file__).parents[2] / "src" / "smartbroker_plus_sdk" / "_cli"

_DELETED_FILES = [
    "_detail_renderers.py",
]

_CMD_MODULES = [
    "_orders_cmd.py",
    "_positions_cmd.py",
    "_transactions_cmd.py",
    "_orders_modification_cmd.py",
    "_portfolios_cmd.py",
    "_tradeability_cmd.py",
    "_cost_report_cmd.py",
]


def test_detail_renderers_module_deleted() -> None:
    for filename in _DELETED_FILES:
        path = _CLI_PKG / filename
        assert not path.exists(), f"{filename} must be deleted (issue #67)"


def _imported_names(tree: ast.Module) -> frozenset[str]:
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                names.add(alias.asname or alias.name)
    return frozenset(names)


def _source(filename: str) -> ast.Module:
    return parse_module(_CLI_PKG / filename)


def test_no_cmd_module_imports_register_detail_renderer() -> None:
    for filename in _CMD_MODULES:
        names = _imported_names(_source(filename))
        assert (
            "register_detail_renderer" not in names
        ), f"{filename} must not import register_detail_renderer (issue #67)"


def test_no_cmd_module_imports_get_detail_renderer() -> None:
    for filename in _CMD_MODULES:
        names = _imported_names(_source(filename))
        assert (
            "get_detail_renderer" not in names
        ), f"{filename} must not import get_detail_renderer (issue #67)"


def test_all_cmd_modules_import_listview() -> None:
    for filename in _CMD_MODULES:
        names = _imported_names(_source(filename))
        assert (
            "ListView" in names
        ), f"{filename} must import ListView from _output (issue #67)"


def test_output_module_exports_listview_render_helpers() -> None:
    output_path = _CLI_PKG / "_output.py"
    tree = parse_module(output_path)
    top_level_names = {
        node.name
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    }
    assert "ListView" in top_level_names, "_output.py must define ListView"
    assert "render_list" in top_level_names, "_output.py must define render_list"
    assert "render_detail" in top_level_names, "_output.py must define render_detail"

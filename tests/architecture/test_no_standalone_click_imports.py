"""Architecture invariant: the SDK depends on Typer, never on standalone Click.

Typer re-exports every Click type the CLI needs (``typer.Context``,
``typer.CallbackParam``, ``typer.get_text_stream``) and passes its own
subclasses at runtime, so naming the standalone Click type both adds an
undeclared dependency and makes the annotations lie. Typer's vendored
``typer._click`` is private and equally off limits — reaching into it is
what broke static analysis against the Typer line the manifest declares.
"""

import ast
import pathlib
from typing import Callable

import pytest

from tests.architecture._ast_support import (  # private-import-allow: test-suite-internal helper
    parse_module,
)

_SRC = pathlib.Path(__file__).parents[2] / "src"

_Finder = Callable[[ast.Module], list[int]]


def _source_modules() -> list[pathlib.Path]:
    return sorted(_SRC.rglob("*.py"))


def _imports_standalone_click(node: ast.AST) -> bool:
    """True if ``node`` imports standalone Click, aliased or not."""
    if isinstance(node, ast.Import):
        return any(
            alias.name == "click" or alias.name.startswith("click.")
            for alias in node.names
        )
    if isinstance(node, ast.ImportFrom):
        module = node.module or ""
        return module == "click" or module.startswith("click.")
    return False


def _typer_module_names(tree: ast.Module) -> set[str]:
    """Local names bound to the ``typer`` module, including aliases."""
    return {
        alias.asname or "typer"
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
        if alias.name == "typer"
    }


def _imports_private_typer_click(node: ast.AST) -> bool:
    """True if ``node`` imports the vendored Click in any import form."""
    if isinstance(node, ast.Import):
        return any(alias.name.startswith("typer._click") for alias in node.names)
    if isinstance(node, ast.ImportFrom):
        module = node.module or ""
        if module == "typer":
            return any(alias.name == "_click" for alias in node.names)
        return module == "typer._click" or module.startswith("typer._click.")
    return False


def _accesses_private_typer_click(node: ast.AST, typer_names: set[str]) -> bool:
    """True if ``node`` reaches ``_click`` off a name bound to Typer."""
    if not isinstance(node, ast.Attribute) or node.attr != "_click":
        return False
    return isinstance(node.value, ast.Name) and node.value.id in typer_names


def _standalone_click_lines(tree: ast.Module) -> list[int]:
    """Line numbers in ``tree`` that import standalone Click."""
    return [
        getattr(node, "lineno", 0)
        for node in ast.walk(tree)
        if _imports_standalone_click(node)
    ]


def _private_typer_click_lines(tree: ast.Module) -> list[int]:
    """Line numbers in ``tree`` that reach into the private ``typer._click``."""
    typer_names = _typer_module_names(tree)
    found: list[int] = []
    for node in ast.walk(tree):
        imports_it = _imports_private_typer_click(node)
        if imports_it or _accesses_private_typer_click(node, typer_names):
            found.append(getattr(node, "lineno", 0))
    return found


def _offenders(finder: _Finder) -> list[str]:
    found: list[str] = []
    for path in _source_modules():
        tree = parse_module(path)
        found.extend(f"{path.relative_to(_SRC)}:{line}" for line in finder(tree))
    return found


def test_no_source_module_imports_standalone_click() -> None:
    offenders = _offenders(_standalone_click_lines)
    assert not offenders, (
        "standalone Click import found; use Typer's public re-exports "
        f"(typer.Context, typer.CallbackParam, typer.get_text_stream): {offenders}"
    )


def test_no_source_module_references_private_typer_click() -> None:
    offenders = _offenders(_private_typer_click_lines)
    assert not offenders, (
        "reference to the private typer._click module found; use Typer's "
        f"public re-exports instead: {offenders}"
    )


@pytest.mark.parametrize(
    "source",
    [
        pytest.param("import typer._click\n", id="import-submodule"),
        pytest.param("import typer._click as vendored\n", id="import-submodule-as"),
        pytest.param("from typer._click import core\n", id="from-submodule"),
        pytest.param("from typer import _click\n", id="from-typer-import-private"),
        pytest.param("import typer\n\nctx = typer._click.Context\n", id="attribute"),
        pytest.param("import typer as t\n\nctx = t._click.Context\n", id="attr-alias"),
    ],
)
def test_private_typer_click_is_detected(source: str) -> None:
    """Every way of naming the vendored Click has to trip the guard."""
    assert _private_typer_click_lines(ast.parse(source))


@pytest.mark.parametrize(
    "source",
    [
        pytest.param("import typer\n\nctx = typer.Context\n", id="public-reexport"),
        pytest.param("from typer import Context\n", id="public-from-import"),
        pytest.param("_click = object()\n\nctx = _click\n", id="unrelated-local-name"),
    ],
)
def test_public_typer_usage_is_not_flagged(source: str) -> None:
    """The guard must not fire on Typer's supported public surface."""
    assert not _private_typer_click_lines(ast.parse(source))

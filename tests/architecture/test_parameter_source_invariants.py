"""Architecture invariant: no Click ParameterSource enum-identity checks in the CLI.

Typer >= 0.26 vendors Click as ``typer._click``, so a context's
``get_parameter_source()`` returns a member of a *different* ``ParameterSource``
enum class. Comparing that against an imported ``click.core.ParameterSource``
member by identity silently evaluates to ``False``. The canonical test is a
``.name`` string comparison; this guard fails if the brittle identity check
ever returns to a ``_cli`` module.
"""

import ast
import pathlib

from tests.architecture._ast_support import (  # private-import-allow: test-suite-internal helper
    parse_module,
)

_CLI_PKG = pathlib.Path(__file__).parents[2] / "src" / "smartbroker_plus_sdk" / "_cli"


def _is_click_core_parameter_source(node: ast.AST) -> bool:
    """True if ``node`` is the attribute access ``click.core.ParameterSource``."""
    if not (isinstance(node, ast.Attribute) and node.attr == "ParameterSource"):
        return False
    core = node.value
    if not (isinstance(core, ast.Attribute) and core.attr == "core"):
        return False
    package = core.value
    return isinstance(package, ast.Name) and package.id == "click"


def _references_parameter_source(node: ast.AST) -> bool:
    """True if the subtree accesses ``click.core.ParameterSource``."""
    return any(_is_click_core_parameter_source(child) for child in ast.walk(node))


def _cli_modules() -> list[pathlib.Path]:
    return sorted(_CLI_PKG.glob("*.py"))


def test_no_cli_module_compares_against_click_parameter_source() -> None:
    offenders: list[str] = []
    for path in _cli_modules():
        tree = parse_module(path)
        for node in ast.walk(tree):
            if isinstance(node, ast.Compare) and _references_parameter_source(node):
                offenders.append(f"{path.name}:{node.lineno}")
    assert not offenders, (
        "ParameterSource enum-identity comparison found; use a `.name` string "
        f"comparison instead: {offenders}"
    )

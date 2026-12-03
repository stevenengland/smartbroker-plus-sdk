"""The server a cached credential's material reaches comes from its token row.

The token row carries the authorization server that issued its pair, and
``_checked_target.py`` is the one place that turns a stored credential into
that server; the CLI's other modules take it from a ``CheckedTarget``. Every
row the CLI writes is either a browser login's new row, built with that
login's server, environment and alias, or derived from the row the command
started from, which keeps that row's binding. A syntax walk checks both:

- Only ``_checked_target.py`` resolves a stored credential's environment or
  server. ``_auth_cmd.py`` also resolves the selectors of a login that
  creates a credential, and ``_credential.py`` the reserved aliases' API URLs
  and whether a row's named environment still declares the server it
  stored; ``_environments.py`` re-exports the resolvers.
- Only ``_credential_read.py``, where the cache view builds a credential's
  entry and resolves the server its row binds next to the one read of that
  row, reads a token row's binding (``issuer_preferences``, defined in
  ``_credential.py``). Every other module takes the read, or the target
  built from it.
- No CLI module constructs a ``CachedToken`` itself, and only the browser
  login (``_pkce_login.py``) builds one from a token response. A refresh
  derives its row with ``CachedToken.renewed`` and session persistence with
  ``dataclasses.replace`` of the seeded row, so neither names the binding.
"""

import ast
import pathlib
from typing import Iterator

import pytest

from tests.architecture._ast_support import (
    parse_module,
)
from tests.architecture._scoped_module import (
    ScopedModule,
)

_SRC = pathlib.Path(__file__).parents[2] / "src"
_CLI = _SRC / "smartbroker_plus_sdk" / "_cli"
_RESOLVERS = frozenset({"resolve_environment", "resolve_custom_environment"})
_RESOLVING_MODULES = frozenset(
    {"_checked_target.py", "_auth_cmd.py", "_credential.py", "_environments.py"}
)
_BINDING_READER = frozenset({"issuer_preferences"})
_BINDING_MODULES = frozenset({"_credential_read.py", "_credential.py"})
_ROW = "CachedToken"
_FROM_RESPONSE = "from_token_response"
_BROWSER_LOGIN = "_pkce_login.py"


def _cli_modules() -> Iterator[pathlib.Path]:
    return iter(sorted(_CLI.rglob("*.py")))


def _where(path: pathlib.Path, node: ast.AST) -> str:
    return f"{path.relative_to(_SRC)}:{getattr(node, 'lineno', '?')}"


def _named(node: ast.AST, names: frozenset[str]) -> bool:
    if isinstance(node, ast.Name):
        return node.id in names
    if isinstance(node, ast.Attribute):
        return node.attr in names
    if isinstance(node, ast.alias):
        return node.name.rpartition(".")[2] in names
    return False


def _references(tree: ast.Module, names: frozenset[str]) -> list[ast.AST]:
    """Every name, attribute or imported name in ``names``, used or imported."""
    return [node for node in ast.walk(tree) if _named(node, names)]


def _row_constructions(tree: ast.Module) -> list[ast.AST]:
    """Calls that build a ``CachedToken`` directly, by name or through an alias."""
    scoped = ScopedModule(tree)
    built: list[ast.AST] = []
    for node in scoped.nodes:
        if not isinstance(node, ast.Call):
            continue
        callee = node.func
        origin = scoped.origin(callee) or ""
        if _named(callee, frozenset({_ROW})) or origin.endswith(f".{_ROW}"):
            built.append(node)
    return built


def test_only_the_issuer_check_resolves_a_stored_credentials_server() -> None:
    outside = [
        _where(path, node)
        for path in _cli_modules()
        if path.name not in _RESOLVING_MODULES
        for node in _references(parse_module(path), _RESOLVERS)
    ]

    assert outside == []


@pytest.mark.parametrize(
    "source",
    [
        "from smartbroker_plus_sdk._cli._environments import resolve_environment\n",
        "def f(env):\n    return environments.resolve_custom_environment(env)\n",
    ],
    ids=["imported", "attribute"],
)
def test_the_guard_sees_a_server_resolved(source: str) -> None:
    assert _references(ast.parse(source), _RESOLVERS)


def test_only_the_read_reads_a_rows_binding() -> None:
    outside = [
        _where(path, node)
        for path in _cli_modules()
        if path.name not in _BINDING_MODULES
        for node in _references(parse_module(path), _BINDING_READER)
    ]

    assert outside == []


def test_the_guard_sees_a_rows_binding_read() -> None:
    source = (
        "from smartbroker_plus_sdk._cli._credential import issuer_preferences\n"
        "bound = issuer_preferences(token)\n"
    )

    assert len(_references(ast.parse(source), _BINDING_READER)) == 2


def test_no_cli_module_constructs_a_token_row() -> None:
    built = [
        _where(path, node)
        for path in _cli_modules()
        for node in _row_constructions(parse_module(path))
    ]

    assert built == []


@pytest.mark.parametrize(
    "source",
    [
        "from smartbroker_plus_sdk import CachedToken\nCachedToken('a', 'r', 0.0)\n",
        "from smartbroker_plus_sdk import CachedToken as Row\nRow('a', 'r', 0.0)\n",
        "import smartbroker_plus_sdk\nsmartbroker_plus_sdk.CachedToken('a', 'r', 0.0)\n",
    ],
    ids=["by-name", "aliased", "attribute"],
)
def test_the_guard_sees_a_token_row_constructed(source: str) -> None:
    assert _row_constructions(ast.parse(source))


def test_only_the_browser_login_builds_a_row_from_a_token_response() -> None:
    outside = [
        _where(path, node)
        for path in _cli_modules()
        if path.name != _BROWSER_LOGIN
        for node in _references(parse_module(path), frozenset({_FROM_RESPONSE}))
    ]

    assert outside == []


def test_the_guard_sees_the_browser_login_build_its_row() -> None:
    assert _references(parse_module(_CLI / _BROWSER_LOGIN), frozenset({_FROM_RESPONSE}))

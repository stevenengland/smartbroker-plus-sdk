"""The CLI reaches the cached credentials only through ``_cli/_credential_cache.py``.

A command reads the cache as a ``CacheView`` and gets the stores it writes
through only from ``CredentialCache.migrate``, so it cannot write before it
has migrated, and nothing it reads first renames, writes or prints. That
holds only while no other CLI module builds a token cache, an active-pointer
store, a preferences store, a view or a store bundle of its own, and while
the CLI never touches the SDK's public ``ActiveCredentialStore``, which
renames a legacy file when it is built. The migration policy is the CLI's,
so the stores in ``_auth`` import nothing from ``_cli``. A credential leaves
the cache only through the view, which alone pairs an entry with the read of
its token row.
"""

import ast
import pathlib

import pytest

from tests.architecture._ast_support import (
    parse_module,
)
from tests.architecture._scoped_module import (
    ScopedModule,
)

_PACKAGE = pathlib.Path(__file__).parents[2] / "src" / "smartbroker_plus_sdk"
_CLI = _PACKAGE / "_cli"
_AUTH = _PACKAGE / "_auth"
_OWNER = _CLI / "_credential_cache.py"
_VIEW = _CLI / "_cache_view.py"
_READ_PRODUCER = "read_credential"
_OWNED = [
    "FileTokenCache",
    "ActiveCredentialFile",
    "CredentialPreferencesStore",
    "CredentialStores",
    "CacheView",
]
_RENAMING_STORE = "ActiveCredentialStore"
_CLI_PACKAGE = "smartbroker_plus_sdk._cli"


def _named(scoped: ScopedModule, node: ast.AST, type_name: str) -> bool:
    if isinstance(node, ast.Attribute):
        return node.attr == type_name
    if isinstance(node, ast.Name):
        origin = scoped.origin(node) or ""
        return node.id == type_name or origin.endswith(f".{type_name}")
    return False


def _constructions(tree: ast.Module, type_name: str) -> list[int]:
    scoped = ScopedModule(tree)
    return [
        node.lineno
        for node in scoped.nodes
        if isinstance(node, ast.Call) and _named(scoped, node.func, type_name)
    ]


def _mentions(tree: ast.Module, name: str) -> list[int]:
    scoped = ScopedModule(tree)
    return [
        getattr(node, "lineno", 0)
        for node in scoped.nodes
        if _named(scoped, node, name)
        or (
            isinstance(node, ast.ImportFrom)
            and any(alias.name == name for alias in node.names)
        )
    ]


def _cli_imports(tree: ast.Module) -> list[int]:
    return [
        node.lineno
        for node in ast.walk(tree)
        if (
            isinstance(node, ast.ImportFrom)
            and (node.module or "").startswith(_CLI_PACKAGE)
        )
        or (
            isinstance(node, ast.Import)
            and any(alias.name.startswith(_CLI_PACKAGE) for alias in node.names)
        )
    ]


def _cli_modules() -> list[pathlib.Path]:
    return sorted(_CLI.rglob("*.py"))


@pytest.mark.parametrize("type_name", _OWNED)
def test_only_the_credential_cache_builds_a_cache_store(type_name: str) -> None:
    outside = [
        f"{path.name}:{line}"
        for path in _cli_modules()
        if path != _OWNER
        for line in _constructions(parse_module(path), type_name)
    ]

    assert outside == []


@pytest.mark.parametrize("type_name", _OWNED)
def test_the_guard_sees_the_credential_cache_build_it_once(type_name: str) -> None:
    assert len(_constructions(parse_module(_OWNER), type_name)) == 1


def test_no_cli_module_names_the_renaming_store() -> None:
    mentions = [
        f"{path.name}:{line}"
        for path in _cli_modules()
        for line in _mentions(parse_module(path), _RENAMING_STORE)
    ]

    assert mentions == []


def test_the_guard_sees_the_renaming_store_imported_and_built() -> None:
    source = (
        "from smartbroker_plus_sdk import ActiveCredentialStore\n"
        "def f(d):\n    return ActiveCredentialStore(d)\n"
    )

    assert _mentions(ast.parse(source), _RENAMING_STORE) == [1, 3]


def test_no_auth_module_imports_the_cli() -> None:
    imports = [
        f"{path.relative_to(_AUTH)}:{line}"
        for path in sorted(_AUTH.rglob("*.py"))
        for line in _cli_imports(parse_module(path))
    ]

    assert imports == []


def test_the_guard_sees_a_function_level_cli_import() -> None:
    source = (
        "def derive(key):\n"
        "    from smartbroker_plus_sdk._cli._credential import next_free_alias\n"
        "    import smartbroker_plus_sdk._cli._credential\n"
    )

    assert _cli_imports(ast.parse(source)) == [2, 3]


def test_only_the_cache_view_reads_a_credential() -> None:
    callers = [
        f"{path.name}:{line}"
        for path in _cli_modules()
        if path != _VIEW
        for line in _constructions(parse_module(path), _READ_PRODUCER)
    ]

    assert callers == []


def test_the_guard_sees_the_cache_view_read_a_credential() -> None:
    assert _constructions(parse_module(_VIEW), _READ_PRODUCER) != []

"""Only the issuer check produces the value that reaches a cached credential's sinks.

``CheckedTarget`` carries a cached credential that no selector contradicts.
The type checker makes every sink take one; this guard makes sure nothing but
``_cli/_checked_target.py`` builds one or names the class as a value, so
holding one means the check ran, and that nothing else reaches into that
module past its public producers. A syntax walk cannot see
``dataclasses.replace`` or ``type(target)(...)`` build one, so the type itself
refuses every construction its producers did not make.
"""

import ast
import dataclasses
import pathlib
from typing import Any, Iterator

import pytest

from smartbroker_plus_sdk._cli._checked_target import CheckedTarget, check_target
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._credential import CredentialEntry
from tests.architecture._ast_support import (
    parse_module,
)
from tests.architecture._scoped_module import (
    ScopedModule,
)

_SRC = pathlib.Path(__file__).parents[2] / "src"
_PACKAGE = _SRC / "smartbroker_plus_sdk"
_CHECKED_TARGET_MODULE = "smartbroker_plus_sdk._cli._checked_target"
_CHECKED_TARGET_FILE = _PACKAGE / "_cli" / "_checked_target.py"
_TYPE = "CheckedTarget"
_PUBLIC = frozenset({_TYPE, "check_target", "check_targets"})


def _modules() -> Iterator[pathlib.Path]:
    return iter(sorted(_PACKAGE.rglob("*.py")))


def _where(path: pathlib.Path, node: ast.AST) -> str:
    return f"{path.relative_to(_SRC)}:{getattr(node, 'lineno', '?')}"


def _builds_checked_target(scoped: ScopedModule, call: ast.Call) -> bool:
    callee = call.func
    if isinstance(callee, ast.Attribute):
        return callee.attr == _TYPE
    if isinstance(callee, ast.Name):
        origin = scoped.origin(callee) or ""
        return callee.id == _TYPE or origin.endswith(f".{_TYPE}")
    return False


def _constructions(path: pathlib.Path) -> list[str]:
    scoped = ScopedModule(parse_module(path))
    return [
        _where(path, node)
        for node in scoped.nodes
        if isinstance(node, ast.Call) and _builds_checked_target(scoped, node)
    ]


def _annotations(tree: ast.AST) -> set[ast.AST]:
    """Every node written inside an annotation, where naming the class builds nothing."""
    roots: list[ast.expr] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.arg) and node.annotation:
            roots.append(node.annotation)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.returns:
            roots.append(node.returns)
        if isinstance(node, ast.AnnAssign):
            roots.append(node.annotation)
    return {inner for root in roots for inner in ast.walk(root)}


def _names_checked_target(scoped: ScopedModule, node: ast.AST) -> bool:
    if isinstance(node, ast.Attribute):
        return node.attr == _TYPE
    if isinstance(node, ast.Name):
        origin = scoped.origin(node) or ""
        return node.id == _TYPE or origin.endswith(f".{_TYPE}")
    return False


def _value_references(tree: ast.Module) -> list[ast.AST]:
    """Places the class is named as a value: an alias or a call builds from those."""
    scoped = ScopedModule(tree)
    in_annotation = _annotations(tree)
    return [
        node
        for node in scoped.nodes
        if node not in in_annotation and _names_checked_target(scoped, node)
    ]


def _private_reaches(path: pathlib.Path) -> list[str]:
    """Names other than the public producers taken from the checked-target module."""
    scoped = ScopedModule(parse_module(path))
    reaches: list[str] = []
    for node in scoped.nodes:
        if isinstance(node, ast.ImportFrom) and node.module == _CHECKED_TARGET_MODULE:
            reaches.extend(
                f"{_where(path, node)} {alias.name}"
                for alias in node.names
                if alias.name not in _PUBLIC
            )
        if isinstance(node, ast.Attribute) and node.attr not in _PUBLIC:
            if scoped.origin(node.value) == _CHECKED_TARGET_MODULE:
                reaches.append(f"{_where(path, node)} {node.attr}")
    return reaches


def test_checked_target_is_built_only_by_its_own_module() -> None:
    outside = [
        site
        for path in _modules()
        if path != _CHECKED_TARGET_FILE
        for site in _constructions(path)
    ]

    assert outside == []


def test_the_guard_sees_the_producers_own_construction() -> None:
    assert _constructions(_CHECKED_TARGET_FILE)


def test_checked_target_is_named_outside_its_module_only_as_a_type() -> None:
    outside = [
        _where(path, node)
        for path in _modules()
        if path != _CHECKED_TARGET_FILE
        for node in _value_references(parse_module(path))
    ]

    assert outside == []


@pytest.mark.parametrize(
    "source",
    [
        "make = CheckedTarget\n",
        "def f():\n    return [CheckedTarget]\n",
        "def f(m):\n    return m.CheckedTarget\n",
        "from smartbroker_plus_sdk._cli._checked_target import CheckedTarget as T\n"
        "make = T\n",
    ],
)
def test_the_guard_sees_the_class_named_as_a_value(source: str) -> None:
    assert _value_references(ast.parse(source))


def test_the_guard_lets_annotations_name_the_class() -> None:
    source = (
        "def f(t: CheckedTarget) -> list[CheckedTarget]:\n"
        "    held: tuple[CheckedTarget, str]\n"
    )

    assert _value_references(ast.parse(source)) == []


def test_no_module_reaches_past_the_public_producers() -> None:
    reaches = [site for path in _modules() for site in _private_reaches(path)]

    assert reaches == []


def _entry(environment: str) -> CredentialEntry:
    return CredentialEntry(
        cache_key=f"https://api.example|{environment}",
        base_url="https://api.example",
        client_id=environment,
        alias=None,
        environment=environment,
        auth_base_override=None,
        is_active=True,
    )


def _checked() -> CheckedTarget:
    return check_target(CliContext(), _entry("sand"))


def test_replace_cannot_swap_the_entry_of_a_checked_target() -> None:
    target: Any = _checked()

    with pytest.raises((TypeError, ValueError)):
        dataclasses.replace(target, entry=_entry("prod"))


def test_the_class_reached_through_an_instance_builds_nothing() -> None:
    target = _checked()
    build: Any = type(target)

    with pytest.raises(TypeError):
        build(_entry("prod"), target.issuer)


def test_the_class_under_another_name_builds_nothing() -> None:
    build: Any = CheckedTarget

    with pytest.raises(TypeError):
        build(_entry("prod"), None)


def test_a_made_up_proof_builds_nothing() -> None:
    build: Any = CheckedTarget

    with pytest.raises(TypeError):
        build(_entry("prod"), None, object())


def test_the_producers_still_build_one() -> None:
    target = _checked()

    assert target.entry == _entry("sand")
    assert target.issuer is not None

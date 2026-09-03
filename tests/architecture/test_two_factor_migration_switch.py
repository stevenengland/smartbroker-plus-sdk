"""Architecture invariants for the two-factor migration switch.

The switch is a release decision with exactly one definition, read by the
guard and by the CLI. Nothing may turn it into runtime configuration:
there is no environment variable behind it, no client constructor
argument for it and no CLI flag naming it.
"""

# Exercises internal source paths; retains internal imports per public-surface exception rule (see issue #45).

import ast
import pathlib
from typing import Optional

from tests.architecture._ast_support import (  # private-import-allow: test-suite-internal helper
    parse_module,
)

_SRC_ROOT = pathlib.Path(__file__).parents[2] / "src"
_PKG = _SRC_ROOT / "smartbroker_plus_sdk"

_SWITCH = "TWO_FACTOR_ENABLED"
_SWITCH_MODULE = "_two_factor_migration.py"
_DEFINING_MODULE = "smartbroker_plus_sdk._two_factor_migration"
_GUARD_MODULE = "_transport/_two_factor_guard.py"
_CLIENT_MODULE = "_client.py"
_CLI_PACKAGE = "_cli"
_CONSUMERS = (
    _GUARD_MODULE,
    "_cli/_two_factor_resolver.py",
    "_cli/_client_factory.py",
    "_cli/_auth_two_factor_cmd.py",
    "_cli/_error_handler.py",
)
_OPTION_CLASSES = ("TwoFactorGuardOptions", "AsyncTwoFactorGuardOptions")
_CLIENT_CLASSES = ("SmartbrokerClient", "AsyncSmartbrokerClient")
_FIELD = "two_factor_enabled"
_FLAG_SPELLINGS = ("two-factor-enabled", "2fa-enabled")
_ENVIRONMENT_READERS = ("environ", "getenv")


def _parse(rel: str) -> ast.Module:
    return parse_module(_PKG / rel)


def _module_level_assign_names(tree: ast.Module) -> list[str]:
    names: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.Assign):
            names.extend(
                target.id for target in node.targets if isinstance(target, ast.Name)
            )
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.append(node.target.id)
    return names


def _imports_switch_from_defining_module(tree: ast.Module) -> bool:
    return any(
        node.module == _DEFINING_MODULE
        and any(alias.name == _SWITCH for alias in node.names)
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
    )


def _class_def(tree: ast.Module, class_name: str) -> ast.ClassDef:
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            return node
    raise AssertionError(f"class {class_name} not found")


def _is_switch_target(target: ast.expr) -> bool:
    return isinstance(target, ast.Name) and target.id == _FIELD


def _field_default(tree: ast.Module, class_name: str) -> Optional[ast.expr]:
    for statement in _class_def(tree, class_name).body:
        if isinstance(statement, ast.AnnAssign) and _is_switch_target(statement.target):
            return statement.value
    raise AssertionError(f"{class_name} has no '{_FIELD}' field")


def _init_argument_names(tree: ast.Module, class_name: str) -> list[str]:
    for statement in _class_def(tree, class_name).body:
        if isinstance(statement, ast.FunctionDef) and statement.name == "__init__":
            spec = statement.args
            every = spec.posonlyargs + spec.args + spec.kwonlyargs
            return [argument.arg for argument in every]
    raise AssertionError(f"{class_name} has no __init__")


def _cli_modules() -> list[pathlib.Path]:
    return sorted((_PKG / _CLI_PACKAGE).rglob("*.py"))


class TestSwitchHasOneDefinition:
    """The switch is defined once and read by name everywhere else."""

    def test_switch_is_assigned_in_exactly_one_module(self) -> None:
        definers = [
            str(path.relative_to(_PKG))
            for path in sorted(_PKG.rglob("*.py"))
            if _SWITCH in _module_level_assign_names(parse_module(path))
        ]

        assert definers == [_SWITCH_MODULE], f"switch assigned in {definers}"

    def test_every_consumer_imports_the_switch_by_name(self) -> None:
        offenders = [
            rel
            for rel in _CONSUMERS
            if not _imports_switch_from_defining_module(_parse(rel))
        ]

        assert not offenders, f"do not import {_SWITCH} from its module: {offenders}"

    def test_guard_option_defaults_are_the_switch_itself(self) -> None:
        tree = _parse(_GUARD_MODULE)

        for class_name in _OPTION_CLASSES:
            default = _field_default(tree, class_name)
            assert (
                isinstance(default, ast.Name) and default.id == _SWITCH
            ), f"{class_name}.{_FIELD} restates a literal instead of reading {_SWITCH}"

    def test_cli_branches_read_the_switch_rather_than_a_literal(self) -> None:
        for rel in _CONSUMERS[1:]:
            names = {
                node.id for node in ast.walk(_parse(rel)) if isinstance(node, ast.Name)
            }
            assert _SWITCH in names, f"{rel}: imports {_SWITCH} but never reads it"


class TestSwitchIsInternalOnly:
    """No public surface — environment, constructor or flag — reaches the switch."""

    def test_defining_module_reads_no_environment_variable(self) -> None:
        tree = _parse(_SWITCH_MODULE)
        referenced = {
            node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)
        } | {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}

        assert not referenced & set(
            _ENVIRONMENT_READERS
        ), f"{_SWITCH_MODULE} reads the environment: {referenced}"

    def test_client_constructors_do_not_accept_the_switch(self) -> None:
        tree = _parse(_CLIENT_MODULE)

        for class_name in _CLIENT_CLASSES:
            arguments = _init_argument_names(tree, class_name)
            assert _FIELD not in arguments, f"{class_name}.__init__ exposes {_FIELD}"

    def test_no_cli_command_takes_the_switch_as_a_parameter(self) -> None:
        offenders = [
            str(path.relative_to(_PKG))
            for path in _cli_modules()
            for node in ast.walk(parse_module(path))
            if isinstance(node, ast.arg) and node.arg == _FIELD
        ]

        assert not offenders, f"CLI parameters named {_FIELD}: {offenders}"

    def test_no_cli_module_declares_a_flag_for_the_switch(self) -> None:
        sources = {path: path.read_text(encoding="utf-8") for path in _cli_modules()}
        offenders = [
            f"{path.relative_to(_PKG)}: {spelling}"
            for path, source in sources.items()
            for spelling in _FLAG_SPELLINGS
            if spelling in source
        ]

        assert not offenders, f"CLI flag spellings for the switch: {offenders}"

"""The syntax walk behind the public-surface sweep.

``test_tests_use_the_public_surface.py`` states the invariant and runs the
sweep; this module finds the references it judges: imports, attribute chains
and module paths named as strings that reach an internal SDK module, and any
reach into ``tests/architecture/`` from outside it. It also holds the sweep's
scope, the tracked sources under ``tests/``, ``tools/`` and ``examples/``, and
the one operator-tool allowance.
"""

import ast
import functools
import pathlib
import subprocess
from typing import Iterable, NamedTuple, Optional

from tests.architecture._ast_support import (
    parse_module,
)
from tests.architecture._scoped_module import (
    ScopedModule,
)

_ROOT = pathlib.Path(__file__).parents[2]
PACKAGE = "smartbroker_plus_sdk"
_ARCHITECTURE = "tests.architecture"
_EXEMPT_PREFIXES = ("tests/architecture/",)
PUBLIC_MODULES = frozenset(
    f"{PACKAGE}.{name}"
    for name in ("__main__", "account", "exceptions", "market", "trading")
)
_ATTRIBUTE_CALLS = frozenset({"getattr", "hasattr", "setattr", "delattr"})
_MODULE_PATH_CALLS: dict[str, tuple[str, ...]] = {
    "import_module": ("name", "package"),
    "find_spec": ("name", "package"),
    "__import__": ("name", "globals", "locals", "fromlist"),
    "run_module": ("mod_name",),
    "when": ("obj",),
    "when2": ("fn",),
    "patch": ("fn",),
    "spy2": ("fn",),
    "expect": ("obj",),
    "verify": ("obj",),
    "unstub": ("objs",),
    "setattr": ("target",),
    "delattr": ("target",),
}
_SYS_MODULES_METHODS = frozenset({"get", "pop", "setdefault"})
_SYS_MODULES_PATCHES = frozenset({"setitem", "delitem"})


class Reference(NamedTuple):
    """One reference into an internal module, located by line."""

    line: int
    module: str


class Scope(NamedTuple):
    """A module's nodes with their names resolved, and its string constants."""

    module: ScopedModule
    constants: dict[str, str]


class ToolAllowance(NamedTuple):
    """Internal modules an operator tool may use for good, and why."""

    modules: frozenset[str]
    reason: str


TOOL_ALLOWANCES = {
    "tools/sandbox_credential.py": ToolAllowance(
        modules=frozenset({"smartbroker_plus_sdk._auth._credential_prefs"}),
        reason=(
            "sandbox cache preflight; it reads the issuer 'sbplus auth login' "
            "stored for the sandbox credential, which has no public reader, "
            "and publishing one would version the CLI's on-disk format"
        ),
    ),
}


def is_private(component: str) -> bool:
    """True for ``_name``, false for a public name and for a ``__dunder__``."""
    return component.startswith("_") and not component.startswith("__")


def _is_in_package(dotted: str) -> bool:
    """True when ``dotted`` is the SDK package or a path below it."""
    return dotted == PACKAGE or dotted.startswith(f"{PACKAGE}.")


def _is_internal(dotted: str) -> bool:
    """True when a path into the SDK passes through a private component."""
    return _is_in_package(dotted) and any(map(is_private, dotted.split(".")))


def _is_public_module(dotted: str) -> bool:
    """True for the package itself and for its public sub-namespaces."""
    return dotted == PACKAGE or dotted in PUBLIC_MODULES


def _module_chain(dotted: str) -> list[str]:
    """The leading components of ``dotted`` that still name a module.

    A private component names an internal module, and so does a public
    sub-namespace; the first other public name is an attribute, and the
    chain ends before it.
    """
    parts = dotted.split(".")
    chain = parts[:1]
    for part in parts[1:]:
        if not is_private(part) and ".".join([*chain, part]) not in PUBLIC_MODULES:
            break
        chain.append(part)
    return chain


def _internal_prefix(dotted: str) -> Optional[str]:
    """The module path up to its last private component, or ``None``.

    An attribute chain or a patch target runs past the module into the names
    it holds, so the trailing public names are attributes, not modules.
    """
    if not _is_in_package(dotted):
        return None
    chain = _module_chain(dotted)
    private = [index for index, part in enumerate(chain) if is_private(part)]
    return ".".join(chain[: private[-1] + 1]) if private else None


def _absolute(name: str, package: Optional[str]) -> str:
    """``name`` with its leading dots resolved against ``package``."""
    stripped = name.lstrip(".")
    if stripped == name or not package:
        return name
    base = package.rsplit(".", len(name) - len(stripped) - 1)[0]
    return f"{base}.{stripped}" if stripped else base


def _folded(node: Optional[ast.AST], constants: dict[str, str]) -> Optional[str]:
    """The string ``node`` spells from literals and module constants alone."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return constants.get(node.id)
    if isinstance(node, ast.FormattedValue) and node.format_spec is None:
        return _folded(node.value, constants)
    parts = _string_parts(node)
    return None if parts is None else _joined(parts, constants)


def _string_parts(node: Optional[ast.AST]) -> Optional[list[ast.expr]]:
    """The pieces a concatenation or an f-string is built from."""
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return [node.left, node.right]
    if isinstance(node, ast.JoinedStr):
        return node.values
    return None


def _joined(parts: list[ast.expr], constants: dict[str, str]) -> Optional[str]:
    """The concatenation of ``parts``, or ``None`` if any of them is dynamic."""
    strings = [_folded(part, constants) for part in parts]
    known = [string for string in strings if string is not None]
    return "".join(known) if len(known) == len(parts) else None


def _assignment(node: ast.stmt) -> tuple[Optional[str], Optional[ast.expr]]:
    """The single name a top-level assignment binds, and its value."""
    if isinstance(node, ast.Assign) and len(node.targets) == 1:
        target = node.targets[0]
        if isinstance(target, ast.Name):
            return target.id, node.value
    if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
        return node.target.id, node.value
    return None, None


def _module_constants(tree: ast.Module) -> dict[str, str]:
    """Top-level names bound to a string the module spells out in full."""
    constants: dict[str, str] = {}
    for node in tree.body:
        name, value = _assignment(node)
        folded = _folded(value, constants)
        if name and folded is not None:
            constants[name] = folded
    return constants


def _scope(tree: ast.Module) -> Scope:
    return Scope(ScopedModule(tree), _module_constants(tree))


def _called_names(node: ast.Call, module: ScopedModule) -> list[str]:
    """The bare names a call goes by, ``f`` in both ``f()`` and ``m.f()``.

    A bare ``f`` that aliases an import also goes by the name it was imported
    as, so ``load`` from ``import_module as load`` is ``import_module`` too.
    """
    if isinstance(node.func, ast.Attribute):
        return [node.func.attr]
    if not isinstance(node.func, ast.Name):
        return []
    origin = module.origin(node.func)
    return [node.func.id, *([origin.rsplit(".", 1)[-1]] if origin else [])]


def _called_one_of(
    node: ast.Call, names: Iterable[str], module: ScopedModule
) -> Optional[str]:
    """The name in ``names`` the call goes by, if any."""
    return next((name for name in _called_names(node, module) if name in names), None)


def _access(node: ast.AST, scope: Scope) -> Optional[tuple[ast.expr, str]]:
    """``(receiver, name)`` when ``node`` reads a constant-named attribute."""
    if isinstance(node, ast.Attribute):
        return node.value, node.attr
    if not isinstance(node, ast.Call):
        return None
    if not _called_one_of(node, _ATTRIBUTE_CALLS, scope.module):
        return None
    if len(node.args) < 2:
        return None
    name = _folded(node.args[1], scope.constants)
    return (node.args[0], name) if name else None


def _dotted(node: ast.expr, scope: Scope) -> Optional[str]:
    """The dotted path an access chain spells off a bound SDK module."""
    if isinstance(node, ast.Name):
        origin = scope.module.origin(node)
        return origin if origin and _is_public_module(origin) else None
    step = _access(node, scope)
    if step is None:
        return None
    base = _dotted(step[0], scope)
    return f"{base}.{step[1]}" if base else None


def _outermost_accesses(scope: Scope) -> list[ast.expr]:
    """Access nodes that are not the receiver of a longer chain."""
    steps = [
        (node, _access(node, scope))
        for node in scope.module.nodes
        if isinstance(node, ast.expr)
    ]
    accesses = [(node, step) for node, step in steps if step]
    receivers = {id(step[0]) for _, step in accesses}
    return [node for node, _ in accesses if id(node) not in receivers]


def _attribute_references(scope: Scope) -> list[Reference]:
    """Internal modules reached by attribute access off a bound SDK module."""
    found: list[Reference] = []
    for node in _outermost_accesses(scope):
        prefix = _internal_prefix(_dotted(node, scope) or "")
        if prefix:
            found.append(Reference(node.lineno, prefix))
    return found


def _fromlist(node: Optional[ast.expr], constants: dict[str, str]) -> list[str]:
    """The constant names an ``__import__`` ``fromlist`` carries."""
    if not isinstance(node, (ast.List, ast.Tuple)):
        return []
    names = (_folded(element, constants) for element in node.elts)
    return [name for name in names if name]


def _call_paths(node: ast.Call, scope: Scope) -> list[str]:
    """The module paths a call to the import machinery or a patcher names."""
    called = _called_one_of(node, _MODULE_PATH_CALLS, scope.module)
    if called is None:
        return []
    params = _MODULE_PATH_CALLS[called]
    constants = scope.constants
    bound: dict[str, ast.expr] = dict(zip(params, node.args))
    bound.update((kw.arg, kw.value) for kw in node.keywords if kw.arg)
    name = _folded(bound.get(params[0]), constants)
    if name is None:
        return []
    name = _absolute(name, _folded(bound.get("package"), constants))
    return [
        name,
        *(f"{name}.{entry}" for entry in _fromlist(bound.get("fromlist"), constants)),
    ]


def _is_sys_modules(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Attribute)
        and node.attr == "modules"
        and isinstance(node.value, ast.Name)
        and node.value.id == "sys"
    )


def _sys_modules_key(node: ast.AST) -> Optional[ast.expr]:
    """The key a ``sys.modules`` lookup or patch names, if ``node`` is one."""
    if isinstance(node, ast.Subscript):
        return node.slice if _is_sys_modules(node.value) else None
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        return _sys_modules_call_key(node, node.func)
    return None


def _sys_modules_call_key(node: ast.Call, func: ast.Attribute) -> Optional[ast.expr]:
    """The key ``sys.modules.get(key)`` or ``monkeypatch.delitem(sys.modules, key)`` names."""
    if func.attr in _SYS_MODULES_METHODS and _is_sys_modules(func.value):
        return node.args[0] if node.args else None
    if (
        func.attr in _SYS_MODULES_PATCHES
        and node.args
        and _is_sys_modules(node.args[0])
    ):
        return node.args[1] if len(node.args) > 1 else None
    return None


def _named_paths(node: ast.AST, scope: Scope) -> list[str]:
    """Every module path ``node`` names as a string."""
    key = _folded(_sys_modules_key(node), scope.constants)
    paths = [key] if key else []
    if isinstance(node, ast.Call):
        paths.extend(_call_paths(node, scope))
    return paths


def _string_references(scope: Scope) -> list[Reference]:
    """Internal modules named as a string to the import machinery or a patcher."""
    found: list[Reference] = []
    for node in scope.module.nodes:
        for path in _named_paths(node, scope):
            prefix = _internal_prefix(path)
            if prefix:
                found.append(Reference(getattr(node, "lineno", 0), prefix))
    return found


def _from_import_modules(node: ast.ImportFrom) -> list[str]:
    """Internal modules a ``from … import …`` names, if it is the SDK's."""
    module = node.module or ""
    if node.level or not _is_in_package(module):
        return []
    if _is_internal(module):
        return [module]
    dotted = (f"{module}.{alias.name}" for alias in node.names)
    return [name for name in dotted if _is_internal(name)]


def _import_modules(node: ast.AST) -> list[str]:
    """Internal modules an import statement names."""
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names if _is_internal(alias.name)]
    if isinstance(node, ast.ImportFrom):
        return _from_import_modules(node)
    return []


def _import_references(scope: Scope) -> list[Reference]:
    """Internal modules named by an import statement, at any nesting."""
    return [
        Reference(getattr(node, "lineno", 0), module)
        for node in scope.module.nodes
        for module in _import_modules(node)
    ]


def internal_references(tree: ast.Module) -> list[Reference]:
    """Every reference in ``tree`` into an internal SDK module, by line."""
    scope = _scope(tree)
    found = [
        *_import_references(scope),
        *_attribute_references(scope),
        *_string_references(scope),
    ]
    return sorted(set(found))


def _is_architecture(dotted: str) -> bool:
    return dotted == _ARCHITECTURE or dotted.startswith(f"{_ARCHITECTURE}.")


def _imported_modules(node: ast.AST, package: str) -> list[str]:
    """The absolute modules and names an import statement reaches."""
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if not isinstance(node, ast.ImportFrom):
        return []
    module = _absolute("." * node.level + (node.module or ""), package)
    return [module, *(f"{module}.{alias.name}" for alias in node.names)]


def architecture_imports(tree: ast.Module, package: str) -> list[Reference]:
    """Every place ``tree``, a module of ``package``, reaches the exempt tree."""
    scope = _scope(tree)
    found: list[Reference] = []
    for node in scope.module.nodes:
        named = [*_imported_modules(node, package), *_named_paths(node, scope)]
        hit = next((name for name in named if _is_architecture(name)), None)
        if hit:
            found.append(Reference(getattr(node, "lineno", 0), hit))
    return sorted(found)


def swept_modules() -> list[str]:
    """Every tracked Python source under ``tests/``, ``tools/`` and ``examples/``, repo-relative.

    Asking git rather than walking the directory drops pytest's scratch tree
    and every cache by construction, as the locale guard does.
    """
    listed = subprocess.run(
        ["git", "ls-files", "--", "tests", "tools", "examples"],
        cwd=_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    return sorted(line for line in listed.stdout.splitlines() if line.endswith(".py"))


def _is_exempt(path: str) -> bool:
    """True for the trees whose job is to assert on the module graph."""
    return path.startswith(_EXEMPT_PREFIXES)


@functools.cache
def swept_trees() -> dict[str, ast.Module]:
    """The parsed source of every non-exempt swept module."""
    return {
        path: parse_module(_ROOT / path)
        for path in swept_modules()
        if not _is_exempt(path)
    }


def package_of(path: str) -> str:
    """The dotted package a repo-relative module path belongs to."""
    return ".".join(pathlib.PurePosixPath(path).parent.parts)


def _tolerated(path: str) -> frozenset[str]:
    """Internal modules the tool allowance of ``path`` names, if it has one."""
    allowance = TOOL_ALLOWANCES.get(path)
    return allowance.modules if allowance else frozenset()


def references_by_file() -> dict[str, list[Reference]]:
    """Internal references in every non-exempt swept file that has any."""
    found: dict[str, list[Reference]] = {}
    for path, tree in swept_trees().items():
        references = internal_references(tree)
        if references:
            found[path] = references
    return found


def violations_of(found: dict[str, list[Reference]]) -> list[str]:
    """``path:line module`` for every reference no tool allowance names."""
    return [
        f"{path}:{ref.line} {ref.module}"
        for path, references in found.items()
        for ref in references
        if ref.module not in _tolerated(path)
    ]


def stale_entries(
    listed: dict[str, frozenset[str]],
    found: dict[str, list[Reference]],
) -> list[str]:
    """``path module`` for every allowed pair the tree no longer contains."""
    stale: list[str] = []
    for path, modules in sorted(listed.items()):
        present = {ref.module for ref in found.get(path, [])}
        stale.extend(f"{path} {module}" for module in sorted(modules - present))
    return stale

"""Architecture invariant: the test suite reaches the SDK through its public surface.

A test that imports ``smartbroker_plus_sdk._transport`` pins an implementation
detail the SDK is free to move, so a refactor that keeps every public promise
still breaks the suite, and the suite stops telling a reader what the package
actually guarantees. A test reaches the SDK through ``smartbroker_plus_sdk``,
``.trading``, ``.market``, ``.account`` and ``.exceptions`` instead, or through
a public seam such as an injected transport.

A reference is internal when a component of its dotted path below the package
starts with a single underscore while the path still names a *module*: the
package, one of its public sub-namespaces, or anything under a private
component. Dunders are not private by that reading:
``smartbroker_plus_sdk.__main__`` is the documented ``python -m`` entry point.
A private attribute of a public class or enum, such as
``OrderState._value2member_map_``, is out of scope: the guard polices which
modules a test reaches, not which attributes it reads off public objects.

The guard sees a reference in

- an import, absolute or under ``if TYPE_CHECKING:``, at any nesting;
- attribute access, and ``getattr`` / ``hasattr`` / ``setattr`` / ``delattr``
  with a constant name, off a name an ``import`` or a ``from … import`` bound
  to the package or to a public sub-namespace, resolved in its lexical scope
  so that a parameter or local of the same name shadows the import;
- a string handed to the import machinery (``import_module``, ``__import__``
  with its ``fromlist``, ``find_spec``, ``run_module``), to mockito's patching
  calls, or to ``monkeypatch.setattr`` / ``delattr``, positionally or by
  keyword, with ``package=`` resolving a relative name. Each call is known by
  its name, ``f()`` or ``m.f()``, or through a direct import alias such as
  ``from importlib import import_module as load``;
- a ``sys.modules`` lookup by key: subscript, ``get`` / ``pop`` /
  ``setdefault``, and ``monkeypatch.setitem`` / ``delitem``.

A string counts when it is a literal, a module-level constant, or a
concatenation or f-string built only from those.

Its limits are honest ones. A string computed at run time, a constant defined
inside a function or class, a name rebound after its import, ``sys.modules``
reached under another name, and any other indirection is invisible to a syntax
walk; review is the backstop for those. Any other string literal is left
alone, deliberately: logger names such as
``"smartbroker_plus_sdk._transport._http_transport"`` passed to
``logging.getLogger`` or ``caplog.at_level(logger=…)`` are a logging contract,
and a ``sys.modules`` membership probe or a walk over its keys asserts that a
module was *not* loaded. Relative imports are not the SDK's.

``tests/architecture/`` is exempt for good: structural tests assert on the
module graph itself, which has no public spelling. Because it is exempt, no
other test module may import from it either, or an exempt helper would carry
internals out to the rest of the suite.

The sweep also covers ``tools/``, whose sandbox modules the suite imports.
One file there is allowed named internal modules for good: the sandbox cache
preflight ``tools/sandbox_credential.py``, which reads the stored issuer
through the CLI's preferences store. The allowance lists the exact modules,
so any other internal reference in that file fails like one anywhere else,
and it fails as soon as the allowed reference is gone. Issue #702 migrated
the rest of the suite; there is no backlog and no other tier.

It covers ``examples/`` as well, with no allowance: a reader copies an
example, so an internal reference there would be taught.
"""

import ast
import functools
import pathlib
import pkgutil
import subprocess
from typing import Iterable, NamedTuple, Optional

import pytest

import smartbroker_plus_sdk
from tests.architecture._ast_support import (
    parse_module,
)
from tests.architecture._scoped_module import (
    ScopedModule,
)

_ROOT = pathlib.Path(__file__).parents[2]
_PACKAGE = "smartbroker_plus_sdk"
_ARCHITECTURE = "tests.architecture"
_EXEMPT_PREFIXES = ("tests/architecture/",)
_PUBLIC_MODULES = frozenset(
    f"{_PACKAGE}.{name}"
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


_TOOL_ALLOWANCES = {
    "tools/sandbox_credential.py": ToolAllowance(
        modules=frozenset({"smartbroker_plus_sdk._auth._credential_prefs"}),
        reason=(
            "sandbox cache preflight; it reads the issuer 'sbplus auth login' "
            "stored for the sandbox credential, which has no public reader, "
            "and publishing one would version the CLI's on-disk format"
        ),
    ),
}


def _is_private(component: str) -> bool:
    """True for ``_name``, false for a public name and for a ``__dunder__``."""
    return component.startswith("_") and not component.startswith("__")


def _is_in_package(dotted: str) -> bool:
    """True when ``dotted`` is the SDK package or a path below it."""
    return dotted == _PACKAGE or dotted.startswith(f"{_PACKAGE}.")


def _is_internal(dotted: str) -> bool:
    """True when a path into the SDK passes through a private component."""
    return _is_in_package(dotted) and any(map(_is_private, dotted.split(".")))


def _is_public_module(dotted: str) -> bool:
    """True for the package itself and for its public sub-namespaces."""
    return dotted == _PACKAGE or dotted in _PUBLIC_MODULES


def _module_chain(dotted: str) -> list[str]:
    """The leading components of ``dotted`` that still name a module.

    A private component names an internal module, and so does a public
    sub-namespace; the first other public name is an attribute, and the
    chain ends before it.
    """
    parts = dotted.split(".")
    chain = parts[:1]
    for part in parts[1:]:
        if not _is_private(part) and ".".join([*chain, part]) not in _PUBLIC_MODULES:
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
    private = [index for index, part in enumerate(chain) if _is_private(part)]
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


def _swept_modules() -> list[str]:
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
def _swept_trees() -> dict[str, ast.Module]:
    """The parsed source of every non-exempt swept module."""
    return {
        path: parse_module(_ROOT / path)
        for path in _swept_modules()
        if not _is_exempt(path)
    }


def _package_of(path: str) -> str:
    """The dotted package a repo-relative module path belongs to."""
    return ".".join(pathlib.PurePosixPath(path).parent.parts)


def _tolerated(path: str) -> frozenset[str]:
    """Internal modules the tool allowance of ``path`` names, if it has one."""
    allowance = _TOOL_ALLOWANCES.get(path)
    return allowance.modules if allowance else frozenset()


def _references_by_file() -> dict[str, list[Reference]]:
    """Internal references in every non-exempt swept file that has any."""
    found: dict[str, list[Reference]] = {}
    for path, tree in _swept_trees().items():
        references = internal_references(tree)
        if references:
            found[path] = references
    return found


def _violations(found: dict[str, list[Reference]]) -> list[str]:
    """``path:line module`` for every reference no tool allowance names."""
    return [
        f"{path}:{ref.line} {ref.module}"
        for path, references in found.items()
        for ref in references
        if ref.module not in _tolerated(path)
    ]


def _stale_entries(
    listed: dict[str, frozenset[str]],
    found: dict[str, list[Reference]],
) -> list[str]:
    """``path module`` for every allowed pair the tree no longer contains."""
    stale: list[str] = []
    for path, modules in sorted(listed.items()):
        present = {ref.module for ref in found.get(path, [])}
        stale.extend(f"{path} {module}" for module in sorted(modules - present))
    return stale


def _parse(source: str) -> list[Reference]:
    return internal_references(ast.parse(source))


def test_no_test_module_reaches_into_internal_modules() -> None:
    violations = _violations(_references_by_file())
    assert not violations, (
        "test module references an internal smartbroker_plus_sdk module; import "
        "it from the public surface, export the symbol from the public surface, "
        f"or rewrite the test through a public seam: {violations}"
    )


def test_no_test_module_imports_the_exempt_tree() -> None:
    laundered = [
        f"{path}:{ref.line} {ref.module}"
        for path, tree in _swept_trees().items()
        for ref in architecture_imports(tree, _package_of(path))
    ]
    assert not laundered, (
        "test module imports from tests/architecture, whose exemption would carry "
        "internals out to the rest of the suite; move the test into "
        f"tests/architecture or reach the SDK through its public surface: {laundered}"
    )


def test_the_tool_allowances_never_overstate() -> None:
    listed = {path: allowance.modules for path, allowance in _TOOL_ALLOWANCES.items()}
    stale = _stale_entries(listed, _references_by_file())
    assert not stale, f"tool allowance no longer needed; remove it: {stale}"


def test_the_sweep_reaches_the_modules_it_claims_to_cover() -> None:
    """An empty sweep would satisfy the invariant without checking anything."""
    swept = _swept_modules()

    assert "tests/sandbox/conftest.py" in swept
    assert "tools/sandbox_credential.py" in swept
    assert "examples/sync_quickstart.py" in swept
    assert all(path.startswith(("tests/", "tools/", "examples/")) for path in swept)


def test_the_public_modules_are_the_package_s_public_submodules() -> None:
    """A new public sub-namespace must be followed like the existing ones."""
    shipped = {
        f"{_PACKAGE}.{info.name}"
        for info in pkgutil.iter_modules(smartbroker_plus_sdk.__path__)
        if not _is_private(info.name)
    }

    assert shipped == _PUBLIC_MODULES


@pytest.mark.parametrize(
    ("source", "module"),
    [
        pytest.param("import smartbroker_plus_sdk._cli\n", "_cli", id="import"),
        pytest.param(
            "import smartbroker_plus_sdk._cli._app as app\n",
            "_cli._app",
            id="import-submodule-as",
        ),
        pytest.param(
            "from smartbroker_plus_sdk._cli._app import app\n",
            "_cli._app",
            id="from-internal",
        ),
        pytest.param(
            "from smartbroker_plus_sdk.trading._orders import x\n",
            "trading._orders",
            id="from-internal-under-public",
        ),
        pytest.param(
            "from smartbroker_plus_sdk import _cli\n", "_cli", id="from-package-import"
        ),
        pytest.param(
            "from smartbroker_plus_sdk.trading import _orders\n",
            "trading._orders",
            id="from-public-import-private",
        ),
        pytest.param(
            "import smartbroker_plus_sdk\n\nx = smartbroker_plus_sdk._cli._app.run\n",
            "_cli._app",
            id="attribute",
        ),
        pytest.param(
            "import smartbroker_plus_sdk as sdk\n\nx = sdk._transport\n",
            "_transport",
            id="attribute-alias",
        ),
        pytest.param(
            "import smartbroker_plus_sdk.trading as tr\n\nx = tr._orders.Y\n",
            "trading._orders",
            id="attribute-public-submodule-alias",
        ),
        pytest.param(
            "from smartbroker_plus_sdk import trading\n\nx = trading._orders\n",
            "trading._orders",
            id="attribute-off-from-import",
        ),
        pytest.param(
            "from smartbroker_plus_sdk import trading as t\n\nx = t._orders.Y\n",
            "trading._orders",
            id="attribute-off-from-import-alias",
        ),
        pytest.param(
            "import smartbroker_plus_sdk as sdk\n\nx = getattr(sdk, '_cli')\n",
            "_cli",
            id="getattr",
        ),
        pytest.param(
            "import smartbroker_plus_sdk as sdk\n\n"
            "x = getattr(sdk._cli, '_app').run\n",
            "_cli._app",
            id="getattr-in-a-chain",
        ),
        pytest.param(
            "from smartbroker_plus_sdk import trading\n\n"
            "monkeypatch.setattr(trading, '_orders', None)\n",  # mockito-allow: guard input, not a patch
            "trading._orders",
            id="monkeypatch-setattr-object",
        ),
        pytest.param(
            'importlib.import_module("smartbroker_plus_sdk._cli._app")\n',
            "_cli._app",
            id="import-module",
        ),
        pytest.param(
            'import_module("smartbroker_plus_sdk._cli")\n', "_cli", id="bare-import"
        ),
        pytest.param(
            'import_module(name="smartbroker_plus_sdk._cli")\n',
            "_cli",
            id="import-module-keyword",
        ),
        pytest.param(
            'import_module("._cli", package="smartbroker_plus_sdk")\n',
            "_cli",
            id="import-module-relative",
        ),
        pytest.param(
            'import_module("._cli", "smartbroker_plus_sdk")\n',
            "_cli",
            id="import-module-relative-positional",
        ),
        pytest.param(
            'importlib.import_module("smartbroker_plus_sdk." + "_cli")\n',
            "_cli",
            id="concatenated",
        ),
        pytest.param(
            '_P = "smartbroker_plus_sdk"\n\nimport_module(f"{_P}._cli")\n',
            "_cli",
            id="f-string-of-constants",
        ),
        pytest.param('__import__("smartbroker_plus_sdk._cli")\n', "_cli", id="dunder"),
        pytest.param(
            '__import__("smartbroker_plus_sdk", fromlist=["_cli"])\n',
            "_cli",
            id="dunder-fromlist",
        ),
        pytest.param(
            'importlib.util.find_spec("smartbroker_plus_sdk._cli")\n',
            "_cli",
            id="find-spec",
        ),
        pytest.param(
            'runpy.run_module("smartbroker_plus_sdk._cli._app")\n',
            "_cli._app",
            id="run-module",
        ),
        pytest.param(
            'x = sys.modules["smartbroker_plus_sdk._cli._app"]\n',
            "_cli._app",
            id="sys-modules-subscript",
        ),
        pytest.param(
            'x = sys.modules.get("smartbroker_plus_sdk._cli")\n',
            "_cli",
            id="sys-modules-get",
        ),
        pytest.param(
            'monkeypatch.delitem(sys.modules, "smartbroker_plus_sdk._cli")\n',
            "_cli",
            id="sys-modules-patch",
        ),
        pytest.param(
            'when("smartbroker_plus_sdk._cli._app").run()\n', "_cli._app", id="when"
        ),
        pytest.param(
            'when2("smartbroker_plus_sdk._cli._app.run", 1)\n',
            "_cli._app",
            id="when2",
        ),
        pytest.param(
            'when2(fn="smartbroker_plus_sdk._cli._app.run")\n',
            "_cli._app",
            id="when2-keyword",
        ),
        pytest.param(
            '_TARGET = "smartbroker_plus_sdk._cli._app.run"\n\nwhen2(_TARGET, 1)\n',
            "_cli._app",
            id="patch-target-constant",
        ),
        pytest.param(
            'mockito.patch("smartbroker_plus_sdk._cli._app.run", f)\n',
            "_cli._app",
            id="patch",
        ),
        pytest.param(
            'spy2("smartbroker_plus_sdk._cli._app.run")\n', "_cli._app", id="spy2"
        ),
        pytest.param(
            'expect("smartbroker_plus_sdk._cli._app").run()\n',
            "_cli._app",
            id="expect",
        ),
        pytest.param(
            'verify("smartbroker_plus_sdk._cli._app").run()\n',
            "_cli._app",
            id="verify",
        ),
        pytest.param(
            'unstub("smartbroker_plus_sdk._cli._app")\n', "_cli._app", id="unstub"
        ),
        pytest.param(
            'monkeypatch.setattr("smartbroker_plus_sdk._cli._app.run", f)\n',  # mockito-allow: guard input, not a patch
            "_cli._app",
            id="monkeypatch-setattr-string",
        ),
        pytest.param(
            "with pytest.MonkeyPatch.context() as mp:\n"
            '    mp.delattr("smartbroker_plus_sdk._cli._app.run")\n',
            "_cli._app",
            id="monkeypatch-context-delattr",
        ),
        pytest.param(
            "if TYPE_CHECKING:\n    from smartbroker_plus_sdk._models import M\n",
            "_models",
            id="type-checking",
        ),
        pytest.param(
            "def f():\n    import smartbroker_plus_sdk._cli._output as out\n",
            "_cli._output",
            id="function-local",
        ),
        pytest.param(
            "def test_a():\n"
            "    import smartbroker_plus_sdk as sdk\n"
            "    x = sdk._transport\n",
            "_transport",
            id="attribute-off-function-local-alias",
        ),
        pytest.param(
            "import smartbroker_plus_sdk as sdk\n\n"
            "def test_a():\n"
            "    def inner():\n"
            "        return sdk._transport\n",
            "_transport",
            id="attribute-off-enclosing-alias",
        ),
        pytest.param(
            "import smartbroker_plus_sdk as sdk\n\n"
            "def test_a(sdk=sdk._transport):\n"
            "    pass\n",
            "_transport",
            id="attribute-in-default-of-shadowing-param",
        ),
        pytest.param(
            "from importlib import import_module as load_module\n\n"
            'load_module("smartbroker_plus_sdk._cli")\n',
            "_cli",
            id="import-module-alias",
        ),
        pytest.param(
            "import importlib as il\n\n"
            'il.import_module("smartbroker_plus_sdk._cli")\n',
            "_cli",
            id="importlib-module-alias",
        ),
        pytest.param(
            "from importlib.util import find_spec as spec\n\n"
            'spec("smartbroker_plus_sdk._cli")\n',
            "_cli",
            id="find-spec-alias",
        ),
        pytest.param(
            "from runpy import run_module as run\n\n"
            'run("smartbroker_plus_sdk._cli._app")\n',
            "_cli._app",
            id="run-module-alias",
        ),
        pytest.param(
            "from builtins import __import__ as load\n\n"
            'load("smartbroker_plus_sdk", fromlist=["_cli"])\n',
            "_cli",
            id="dunder-alias",
        ),
        pytest.param(
            "from mockito import when2 as stub\n\n"
            'stub("smartbroker_plus_sdk._cli._app.run", 1)\n',
            "_cli._app",
            id="when2-alias",
        ),
        pytest.param(
            "def test_a():\n"
            "    from mockito import patch as swap\n"
            '    swap("smartbroker_plus_sdk._cli._app.run", f)\n',
            "_cli._app",
            id="function-local-patch-alias",
        ),
        pytest.param(
            "from builtins import getattr as read\n"
            "import smartbroker_plus_sdk as sdk\n\n"
            "x = read(sdk, '_cli')\n",
            "_cli",
            id="getattr-alias",
        ),
    ],
)
def test_internal_references_are_detected(source: str, module: str) -> None:
    """Every way of naming an internal module has to trip the guard."""
    assert [ref.module for ref in _parse(source)] == [f"{_PACKAGE}.{module}"]


@pytest.mark.parametrize(
    "source",
    [
        pytest.param("import smartbroker_plus_sdk\n", id="package"),
        pytest.param("from smartbroker_plus_sdk import Client\n", id="public-name"),
        pytest.param("from smartbroker_plus_sdk.trading import Order\n", id="public"),
        pytest.param("import smartbroker_plus_sdk.__main__ as m\n", id="dunder"),
        pytest.param(
            "from smartbroker_plus_sdk import __version__\n", id="dunder-name"
        ),
        pytest.param("from ._helpers import x\n", id="relative"),
        pytest.param("from tests.sandbox._sandbox_client import c\n", id="test-helper"),
        pytest.param(
            '_LOGGER = "smartbroker_plus_sdk._transport._http_transport"\n',
            id="logger-name",
        ),
        pytest.param(
            '_LOGGER = "smartbroker_plus_sdk._cli._app"\n\n'
            "log = logging.getLogger(_LOGGER)\n",
            id="logger-name-to-get-logger",
        ),
        pytest.param(
            'caplog.at_level(10, logger="smartbroker_plus_sdk._cli._app")\n',
            id="logger-keyword",
        ),
        pytest.param(
            'loaded = "smartbroker_plus_sdk._cli" in sys.modules\n',
            id="sys-modules-probe",
        ),
        pytest.param(
            'cli = "smartbroker_plus_sdk._cli"\n'
            "for name in sorted(sys.modules):\n"
            "    print(name.startswith(cli + '.'))\n",
            id="sys-modules-key-walk",
        ),
        pytest.param(
            'import_module("smartbroker_plus_sdk.trading")\n', id="public-import-module"
        ),
        pytest.param(
            'import_module(f"smartbroker_plus_sdk.{name}")\n', id="dynamic-string"
        ),
        pytest.param("x = client._transport\n", id="private-attribute-on-object"),
        pytest.param(
            "import smartbroker_plus_sdk\n\n"
            "x = smartbroker_plus_sdk.OrderState._value2member_map_\n",
            id="sunder-on-public-enum",
        ),
        pytest.param(
            "from smartbroker_plus_sdk import OrderState\n\n"
            "x = OrderState._value2member_map_\n",
            id="sunder-on-from-imported-class",
        ),
        pytest.param(
            "import smartbroker_plus_sdk as sdk\n\n" "x = getattr(sdk, name)\n",
            id="getattr-dynamic-name",
        ),
        pytest.param(
            "import smartbroker_plus_sdk\n\nx = smartbroker_plus_sdk.__file__\n",
            id="dunder-attribute",
        ),
        pytest.param(
            "def test_a():\n"
            "    import smartbroker_plus_sdk as sdk\n"
            "    x = sdk.SmartbrokerClient\n\n"
            "def test_b(sdk):\n"
            "    x = sdk._transport\n",
            id="function-local-alias-stays-in-its-function",
        ),
        pytest.param(
            "import smartbroker_plus_sdk as sdk\n\n"
            "def test_a(sdk):\n"
            "    x = sdk._transport\n",
            id="parameter-shadows-module-alias",
        ),
        pytest.param(
            "import smartbroker_plus_sdk as sdk\n\n"
            "def test_a():\n"
            "    sdk = make_client()\n"
            "    x = sdk._transport\n",
            id="local-assignment-shadows-module-alias",
        ),
        pytest.param(
            "import smartbroker_plus_sdk as sdk\n\n"
            "def test_a():\n"
            "    x = [sdk._transport for sdk in clients]\n",
            id="comprehension-target-shadows-module-alias",
        ),
        pytest.param(
            "class TestA:\n"
            "    import smartbroker_plus_sdk as sdk\n\n"
            "    def test_b(self):\n"
            "        x = sdk._transport\n",
            id="class-body-alias-is-not-seen-by-its-methods",
        ),
        pytest.param(
            "import smartbroker_plus_sdk as sdk\n\n"
            "def test_a():\n"
            "    x = lambda sdk: sdk._transport\n",
            id="lambda-parameter-shadows-module-alias",
        ),
    ],
)
def test_public_references_are_not_flagged(source: str) -> None:
    """The public surface, dunders and plain strings must stay silent."""
    assert not _parse(source)


def test_every_reference_is_reported_with_its_line() -> None:
    source = (
        "import smartbroker_plus_sdk\n"
        "from smartbroker_plus_sdk._cli import app\n"
        "x = smartbroker_plus_sdk._transport.T\n"
        'when2("smartbroker_plus_sdk._auth._session.f")\n'
    )

    assert _parse(source) == [
        Reference(2, "smartbroker_plus_sdk._cli"),
        Reference(3, "smartbroker_plus_sdk._transport"),
        Reference(4, "smartbroker_plus_sdk._auth._session"),
    ]


def test_the_scoped_walk_reaches_every_node_a_plain_walk_does() -> None:
    """A node the scope walk skipped would be a reference the guard never sees."""
    tree = ast.parse(
        "@deco(a)\n"
        "def f(x: A = d, *r: B, k=e, **kw: C) -> R:\n"
        "    return lambda y=g: [z for z in h if z for w in z] + {k: v for k, v in i}\n"
        "class K(Base, metaclass=M):\n"
        "    try:\n"
        "        pass\n"
        "    except E as err:\n"
        "        global q\n"
        "    match s:\n"
        "        case {'a': p, **rest}:\n"
        "            pass\n"
    )
    plain = {
        id(node) for node in ast.walk(tree) if isinstance(node, (ast.stmt, ast.expr))
    }

    assert plain <= {id(node) for node in ScopedModule(tree).nodes}


def test_an_alias_of_an_internal_module_is_reported_once() -> None:
    """The import is the violation; every use of the alias would only repeat it."""
    source = "import smartbroker_plus_sdk._cli as c\n\nx = c._app.run\n"

    assert _parse(source) == [Reference(1, "smartbroker_plus_sdk._cli")]


@pytest.mark.parametrize(
    "source",
    [
        pytest.param("from tests.architecture import _doc_sources\n", id="from"),
        pytest.param("from tests.architecture._doc_sources import parse\n", id="deep"),
        pytest.param("import tests.architecture._ast_support\n", id="import"),
        pytest.param("from tests import architecture\n", id="from-parent"),
        pytest.param("from ..architecture import _doc_sources\n", id="relative"),
        pytest.param(
            'import_module("tests.architecture._doc_sources")\n', id="import-module"
        ),
        pytest.param(
            "from importlib import import_module as load; "
            'load("tests.architecture._doc_sources")\n',
            id="import-module-alias",
        ),
    ],
)
def test_an_import_of_the_exempt_tree_is_detected(source: str) -> None:
    found = architecture_imports(ast.parse(source), "tests.cli")

    assert [ref.line for ref in found] == [1]


@pytest.mark.parametrize(
    "source",
    [
        pytest.param("from tests.cli._harness import Sbplus\n", id="sibling-helper"),
        pytest.param("from tests import _fake_browser\n", id="root-helper"),
        pytest.param("from .._guards import resolve_spot\n", id="relative-sibling"),
        pytest.param('_DOC = "tests.architecture"\n', id="plain-string"),
    ],
)
def test_other_test_helpers_are_not_the_exempt_tree(source: str) -> None:
    assert not architecture_imports(ast.parse(source), "tests.sandbox.mutating")


def test_a_module_s_package_follows_its_path() -> None:
    assert _package_of("tests/sandbox/mutating/test_oco.py") == "tests.sandbox.mutating"


def test_an_allowance_tolerates_its_modules_and_nothing_else() -> None:
    """An allowance names modules, never a whole file."""
    path = "tools/sandbox_credential.py"
    found = {
        path: [
            Reference(1, "smartbroker_plus_sdk._auth._credential_prefs"),
            Reference(2, "smartbroker_plus_sdk._never_allowed"),
        ],
    }

    assert _violations(found) == [f"{path}:2 smartbroker_plus_sdk._never_allowed"]


def test_an_allowed_reference_that_is_gone_is_stale() -> None:
    listed = {"tests/x.py": frozenset({"smartbroker_plus_sdk._a"})}

    assert _stale_entries(listed, {}) == ["tests/x.py smartbroker_plus_sdk._a"]

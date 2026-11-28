"""A module's nodes, with every name resolved to the import it refers to.

A syntax walk that flattens every import of a module into one table lets a
function-local ``import smartbroker_plus_sdk as sdk`` speak for a fixture
parameter named ``sdk`` in an unrelated test. Python resolves a name in its
own scope first, then in the enclosing functions, then at module level, and a
class body is visible only to the code written directly in it. This module
follows the same rule, so a name counts as an import only where Python would
look it up as one.

Resolution is per scope, not per statement: a name an import binds anywhere
in a scope refers to that import throughout the scope, and a scope that binds
the name only by assignment, parameter, loop target or the like shadows every
outer import of it.

The same walk hands back every node it visited, so a caller that needs both
the nodes and the resolution walks the tree once.
"""

import ast
from dataclasses import dataclass, field
from typing import Iterable, Iterator, Optional, Union

_Binding = tuple[str, Optional[str]]
_Function = Union[ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda]
_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
_COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)


@dataclass
class _Scope:
    """The names one scope binds, split into imports and everything else."""

    parent: Optional["_Scope"]
    is_class: bool = False
    imports: dict[str, str] = field(default_factory=dict)
    bound: set[str] = field(default_factory=set)
    declared_global: set[str] = field(default_factory=set)
    declared_nonlocal: set[str] = field(default_factory=set)

    def module(self) -> "_Scope":
        return self.parent.module() if self.parent else self

    def declare(self, node: Union[ast.Global, ast.Nonlocal]) -> None:
        declared = (
            self.declared_global
            if isinstance(node, ast.Global)
            else self.declared_nonlocal
        )
        declared.update(node.names)

    def binds(self, name: str) -> bool:
        return name in self.imports or name in self.bound

    def search(self, name: str) -> Iterator["_Scope"]:
        """The scopes Python searches for ``name`` used here, innermost first."""
        current: Optional[_Scope] = self
        while current:
            if name in current.declared_global:
                yield current.module()
                return
            visible = current is self or not current.is_class
            if visible and name not in current.declared_nonlocal:
                yield current
            current = current.parent


def _arguments(arguments: ast.arguments) -> list[ast.arg]:
    every = [*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs]
    every.extend(extra for extra in (arguments.vararg, arguments.kwarg) if extra)
    return every


def _argument_header(arguments: ast.arguments) -> list[ast.expr]:
    """Defaults and annotations: evaluated where the function is defined."""
    annotations = [arg.annotation for arg in _arguments(arguments) if arg.annotation]
    defaults = [default for default in arguments.kw_defaults if default]
    return [*arguments.defaults, *defaults, *annotations]


def _import_bindings(node: Union[ast.Import, ast.ImportFrom]) -> list[_Binding]:
    """``(local name, dotted origin)`` an import binds; ``None`` when relative."""
    if isinstance(node, ast.Import):
        return [_plain_import_binding(alias) for alias in node.names]
    origin = None if node.level else node.module
    return [
        (alias.asname or alias.name, f"{origin}.{alias.name}" if origin else None)
        for alias in node.names
        if alias.name != "*"
    ]


def _plain_import_binding(alias: ast.alias) -> _Binding:
    """``import a.b`` binds ``a`` to ``a``; ``import a.b as x`` binds ``x`` to ``a.b``."""
    if alias.asname:
        return alias.asname, alias.name
    top = alias.name.split(".")[0]
    return top, top


def _type_params(node: ast.AST) -> list[ast.AST]:
    """A definition's PEP 695 type parameters; Python 3.11 has none."""
    return list(getattr(node, "type_params", []))


def _plain_binding(node: ast.AST) -> Optional[str]:
    """The name a node other than an import or a name binds, if any."""
    if isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)):
        return node.name
    if isinstance(node, ast.MatchMapping):
        return node.rest
    return None


class ScopedModule:
    """Every node of a module, and the dotted origin of each name that refers to an import.

    ``import a.b`` binds ``a`` to ``a``, ``import a.b as x`` binds ``x`` to
    ``a.b``, and ``from a import b as x`` binds ``x`` to ``a.b``. A relative
    ``from`` import binds a name that shadows, but has no origin.
    """

    def __init__(self, tree: ast.Module) -> None:
        self._tree = tree
        self.nodes: list[ast.AST] = []
        self._uses: list[tuple[ast.Name, _Scope]] = []
        self._origins: dict[int, str] = {}
        self._enter(tree.body, _Scope(parent=None))
        for name, scope in self._uses:
            origin = self._resolve(name.id, scope)
            if origin:
                self._origins[id(name)] = origin

    def origin(self, node: ast.AST) -> Optional[str]:
        """The dotted origin of ``node`` if it is a name that refers to an import."""
        return self._origins.get(id(node))

    def _enter(self, nodes: Iterable[ast.AST], scope: _Scope) -> None:
        for node in nodes:
            self._visit(node, scope)

    def _visit(self, node: ast.AST, scope: _Scope) -> None:
        self.nodes.append(node)
        if isinstance(node, _FUNCTIONS):
            self._open_function(node, scope)
        elif isinstance(node, ast.ClassDef):
            self._open_class(node, scope)
        elif isinstance(node, _COMPREHENSIONS):
            self._open_comprehension(node, scope)
        else:
            self._record(node, scope)
            self._enter(ast.iter_child_nodes(node), scope)

    def _record(self, node: ast.AST, scope: _Scope) -> None:
        if isinstance(node, ast.Name):
            self._record_name(node, scope)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for local, origin in _import_bindings(node):
                self._bind(scope, local, origin)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            scope.declare(node)
        else:
            self._bind(scope, _plain_binding(node), None)

    def _record_name(self, node: ast.Name, scope: _Scope) -> None:
        if isinstance(node.ctx, ast.Load):
            self._uses.append((node, scope))
        else:
            self._bind(scope, node.id, None)

    def _open_function(self, node: _Function, scope: _Scope) -> None:
        """Decorators, defaults and annotations run outside; the body inside."""
        header: list[ast.AST] = list(_argument_header(node.args))
        if not isinstance(node, ast.Lambda):
            self._bind(scope, node.name, None)
            returns = [node.returns] if node.returns else []
            header.extend([*node.decorator_list, *returns, *_type_params(node)])
        self._enter(header, scope)
        inner = _Scope(parent=scope)
        inner.bound.update(arg.arg for arg in _arguments(node.args))
        self._enter(node.body if isinstance(node.body, list) else [node.body], inner)

    def _open_class(self, node: ast.ClassDef, scope: _Scope) -> None:
        """Decorators, bases and keywords run outside; the body inside."""
        self._bind(scope, node.name, None)
        header = [
            *node.decorator_list,
            *node.bases,
            *node.keywords,
            *_type_params(node),
        ]
        self._enter(header, scope)
        self._enter(node.body, _Scope(parent=scope, is_class=True))

    def _open_comprehension(self, node: ast.expr, outer: _Scope) -> None:
        """The first iterable runs outside; targets, filters and results inside."""
        inner = _Scope(parent=outer)
        generators: list[ast.comprehension] = getattr(node, "generators")
        self._visit(generators[0].iter, outer)
        for index, generator in enumerate(generators):
            later = [generator.iter] if index else []
            self._enter([generator.target, *generator.ifs, *later], inner)
        results = ("elt", "key", "value")
        self._enter(
            (getattr(node, name) for name in results if hasattr(node, name)), inner
        )

    def _bind(self, scope: _Scope, name: Optional[str], origin: Optional[str]) -> None:
        if not name or name in scope.declared_nonlocal:
            return
        target = scope.module() if name in scope.declared_global else scope
        if origin:
            target.imports[name] = origin
        else:
            target.bound.add(name)

    def _resolve(self, name: str, scope: _Scope) -> Optional[str]:
        binding = next((each for each in scope.search(name) if each.binds(name)), None)
        return binding.imports.get(name) if binding else None

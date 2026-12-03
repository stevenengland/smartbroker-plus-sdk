"""Only the issuer and secret rules produce the values that reach a cached credential's sinks.

``CheckedTarget`` carries a cached credential that no selector contradicts,
``CredentialRead`` the credential a command resolved paired with
``TokenSnapshot``, the one read of its token row, ``PreparedCredential`` that
target with its token and the secret its policy chose, ``LoginDestination``
the server and secret of a browser login, and ``TokenCommit`` how a command
writes its token, derived from one of the last two. The type checker makes every sink
take one; this guard makes sure nothing but each value's own module builds
one or names its class as a value, so holding one means its rule ran, and that
nothing else reaches into those modules past their public producers. A syntax
walk cannot see ``dataclasses.replace`` or ``type(value)(...)`` build one, so
each type itself refuses every construction its producers did not make.

It also keeps the secret rule in one module: only ``_secret_policy.py`` reads a
``client_secret`` attribute, no CLI module reads the SDK client's private
secret, no code rewrites a context's secret with ``dataclasses.replace`` or
``copy.replace``, only the CLI app builds a context, and only the client
factory builds an SDK client. A read is seen in every form that names the
attribute literally (a dotted read, a string as ``getattr`` takes it, a class
pattern keyword); a name computed at run time, or a class reached through
``type(value)``, is beyond a syntax walk. Only the factory builds a
``ClientSession``, whose one source of credential material is its prepared
value, so persistence and automatic re-login cannot mix two credentials.
"""

import ast
import dataclasses
import pathlib
import typing
from typing import Any, Callable, Iterator

import pytest

from smartbroker_plus_sdk import CachedToken
from smartbroker_plus_sdk._cli._checked_target import (  # private-import-allow: the seam guard checks internal types
    CheckedTarget,
    check_target,
    check_targets,
)
from smartbroker_plus_sdk._cli._client_session import (  # private-import-allow: the seam guard checks internal types
    ClientSession,
)
from smartbroker_plus_sdk._cli._context import (  # private-import-allow: the seam guard checks internal types
    CliContext,
)
from smartbroker_plus_sdk._cli._credential import (  # private-import-allow: the seam guard checks internal types
    Credential,
    CredentialEntry,
)
from smartbroker_plus_sdk._cli._credential_cache import (  # private-import-allow: the seam guard checks internal types
    CredentialCache,
)
from smartbroker_plus_sdk._cli._credential_read import (  # private-import-allow: the seam guard checks internal types
    CredentialRead,
)
from smartbroker_plus_sdk._cli._environments import (  # private-import-allow: the seam guard checks internal types
    AuthEndpoints,
)
from smartbroker_plus_sdk._cli._login_destination import (  # private-import-allow: the seam guard checks internal types
    LoginDestination,
    fallback_destination,
    new_credential_destination,
)
from smartbroker_plus_sdk._cli._prepared_credential import (  # private-import-allow: the seam guard checks internal types
    PreparedCredential,
    prepare_credential,
)
from smartbroker_plus_sdk._cli._seal import (  # private-import-allow: the seam guard checks internal types
    Seal,
)
from smartbroker_plus_sdk._cli._secret_policy import (  # private-import-allow: the seam guard checks internal types
    choose_secret,
)
from smartbroker_plus_sdk._cli._token_commit import (  # private-import-allow: the seam guard checks internal types
    TokenCommit,
    login_commit,
    refresh_commit,
)
from smartbroker_plus_sdk._cli._token_snapshot import (  # private-import-allow: the seam guard checks internal types
    TokenSnapshot,
)
from tests.architecture._ast_support import (
    parse_module,
)
from tests.architecture._cli_credential_values import (
    SECRET,
    cached_read,
    checked,
    entry,
    prepared,
    snapshot,
)
from tests.architecture._scoped_module import (
    ScopedModule,
)

_SRC = pathlib.Path(__file__).parents[2] / "src"
_PACKAGE = _SRC / "smartbroker_plus_sdk"
_CLI = _PACKAGE / "_cli"


@dataclasses.dataclass(frozen=True)
class _Guarded:
    """A value only its own module builds, the names it exports, and one built."""

    type_name: str
    module: str
    public: frozenset[str]
    make: Callable[[pathlib.Path], Any]

    @property
    def file(self) -> pathlib.Path:
        return _SRC / pathlib.Path(*self.module.split(".")).with_suffix(".py")


def _guarded(
    module: str,
    make: Callable[[pathlib.Path], Any],
    type_name: str,
    *producers: str,
) -> _Guarded:
    return _Guarded(
        type_name=type_name,
        module=f"smartbroker_plus_sdk._cli.{module}",
        public=frozenset({type_name, *producers}),
        make=make,
    )


def _login_destination(tmp_path: pathlib.Path) -> LoginDestination:
    return new_credential_destination(
        CliContext(client_secret=SECRET),
        Credential(base_url="https://api.example", client_id="new"),
        checked(tmp_path).require_login_server(),
        CredentialCache(tmp_path).read(),
        environment=None,
    )


_GUARDED = [
    _guarded(
        "_checked_target", checked, "CheckedTarget", "check_target", "check_targets"
    ),
    _guarded(
        "_credential_read",
        lambda tmp_path: cached_read(tmp_path, entry("sand")),
        "CredentialRead",
        "read_credential",
    ),
    _guarded(
        "_token_snapshot",
        lambda tmp_path: snapshot(tmp_path, entry("sand")),
        "TokenSnapshot",
        "snapshot_token",
    ),
    _guarded(
        "_prepared_credential", prepared, "PreparedCredential", "prepare_credential"
    ),
    _guarded(
        "_login_destination",
        _login_destination,
        "LoginDestination",
        "new_credential_destination",
        "fallback_destination",
        "named_destination",
    ),
    _guarded(
        "_token_commit",
        lambda tmp_path: refresh_commit(prepared(tmp_path)),
        "TokenCommit",
        "refresh_commit",
        "login_commit",
    ),
]
_EACH_GUARDED = pytest.mark.parametrize(
    "guarded", _GUARDED, ids=[guarded.type_name for guarded in _GUARDED]
)
_SECRET_ATTRIBUTE = "client_secret"  # pragma: allowlist secret
_PRIVATE_SECRET = "_client_secret"  # pragma: allowlist secret
_SECRET_POLICY_FILE = _CLI / "_secret_policy.py"
_CLIENT_FACTORY_FILE = _CLI / "_client_factory.py"
_SDK_CLIENT = "SmartbrokerClient"


def _modules() -> Iterator[pathlib.Path]:
    return iter(sorted(_PACKAGE.rglob("*.py")))


def _where(path: pathlib.Path, node: ast.AST) -> str:
    return f"{path.relative_to(_SRC)}:{getattr(node, 'lineno', '?')}"


def _names(scoped: ScopedModule, node: ast.AST, type_name: str) -> bool:
    if isinstance(node, ast.Attribute):
        return node.attr == type_name
    if isinstance(node, ast.Name):
        origin = scoped.origin(node) or ""
        return node.id == type_name or origin.endswith(f".{type_name}")
    return False


def _constructions(path: pathlib.Path, type_name: str) -> list[str]:
    scoped = ScopedModule(parse_module(path))
    return [
        _where(path, node)
        for node in scoped.nodes
        if isinstance(node, ast.Call) and _names(scoped, node.func, type_name)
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


def _value_references(tree: ast.Module, type_name: str) -> list[ast.AST]:
    """Places the class is named as a value: an alias or a call builds from those."""
    scoped = ScopedModule(tree)
    in_annotation = _annotations(tree)
    return [
        node
        for node in scoped.nodes
        if node not in in_annotation and _names(scoped, node, type_name)
    ]


def _private_reaches(path: pathlib.Path, guarded: _Guarded) -> list[str]:
    """Names other than the public producers taken from a guarded module."""
    scoped = ScopedModule(parse_module(path))
    reaches: list[str] = []
    for node in scoped.nodes:
        if isinstance(node, ast.ImportFrom) and node.module == guarded.module:
            reaches.extend(
                f"{_where(path, node)} {alias.name}"
                for alias in node.names
                if alias.name not in guarded.public
            )
        if isinstance(node, ast.Attribute) and node.attr not in guarded.public:
            if scoped.origin(node.value) == guarded.module:
                reaches.append(f"{_where(path, node)} {node.attr}")
    return reaches


@_EACH_GUARDED
def test_a_guarded_value_is_built_only_by_its_own_module(guarded: _Guarded) -> None:
    outside = [
        site
        for path in _modules()
        if path != guarded.file
        for site in _constructions(path, guarded.type_name)
    ]

    assert outside == []


@_EACH_GUARDED
def test_the_guard_sees_the_producers_own_construction(guarded: _Guarded) -> None:
    assert _constructions(guarded.file, guarded.type_name)


@_EACH_GUARDED
def test_a_guarded_value_is_named_outside_its_module_only_as_a_type(
    guarded: _Guarded,
) -> None:
    outside = [
        _where(path, node)
        for path in _modules()
        if path != guarded.file
        for node in _value_references(parse_module(path), guarded.type_name)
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
    assert _value_references(ast.parse(source), "CheckedTarget")


def test_the_guard_lets_annotations_name_the_class() -> None:
    source = (
        "def f(t: CheckedTarget) -> list[CheckedTarget]:\n"
        "    held: tuple[CheckedTarget, str]\n"
    )

    assert _value_references(ast.parse(source), "CheckedTarget") == []


@_EACH_GUARDED
def test_no_module_reaches_past_the_public_producers(guarded: _Guarded) -> None:
    reaches = [site for path in _modules() for site in _private_reaches(path, guarded)]

    assert reaches == []


def _names_the_attribute(node: ast.AST, attribute: str) -> bool:
    if isinstance(node, ast.Attribute):
        return node.attr == attribute
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return attribute in node.value.split(".")
    if isinstance(node, ast.MatchClass):
        return attribute in node.kwd_attrs
    return False


def _attribute_reads(tree: ast.Module, attribute: str) -> list[ast.AST]:
    """Every place ``attribute`` is read by name.

    Beside the dotted read this sees the name as a string, which is how
    ``getattr``, ``operator.attrgetter``, ``vars(...)[...]`` and a
    ``**{...}`` keyword reach it, and as a keyword of a class pattern.
    """
    return [node for node in ast.walk(tree) if _names_the_attribute(node, attribute)]


def _cli_modules() -> Iterator[pathlib.Path]:
    return iter(sorted(_CLI.rglob("*.py")))


def test_only_the_secret_policy_reads_a_client_secret_attribute() -> None:
    outside = [
        _where(path, node)
        for path in _cli_modules()
        if path != _SECRET_POLICY_FILE
        for node in _attribute_reads(parse_module(path), _SECRET_ATTRIBUTE)
    ]

    assert outside == []


def test_the_guard_sees_the_secret_policy_read_a_client_secret() -> None:
    assert _attribute_reads(parse_module(_SECRET_POLICY_FILE), _SECRET_ATTRIBUTE)


@pytest.mark.parametrize(
    "source",
    [
        "def f(ctx):\n    return ctx.client_secret\n",
        "def f(ctx):\n    return getattr(ctx, 'client_secret')\n",
        "import operator\nread = operator.attrgetter('ctx.client_secret')\n",
        "def f(ctx):\n    return vars(ctx)['client_secret']\n",
        "def f(token):\n"
        "    match token:\n"
        "        case CachedToken(client_secret=secret):\n"
        "            return secret\n",
    ],
    ids=["attribute", "getattr", "attrgetter", "vars", "class-pattern"],
)
def test_the_guard_sees_a_client_secret_read_in_any_literal_form(source: str) -> None:
    assert _attribute_reads(ast.parse(source), _SECRET_ATTRIBUTE)


def test_no_cli_module_reads_the_sdk_clients_private_secret() -> None:
    reads = [
        _where(path, node)
        for path in _cli_modules()
        for node in _attribute_reads(parse_module(path), _PRIVATE_SECRET)
    ]

    assert reads == []


@pytest.mark.parametrize(
    "source",
    [
        "def f(client):\n    return client._oauth._client_secret\n",
        "def f(client):\n    return getattr(client._oauth, '_client_secret')\n",
        "import operator\nread = operator.attrgetter('_oauth._client_secret')\n",
    ],
    ids=["attribute", "getattr", "attrgetter"],
)
def test_the_guard_sees_a_private_secret_read(source: str) -> None:
    assert _attribute_reads(ast.parse(source), _PRIVATE_SECRET)


_REPLACE_MODULES = ("dataclasses", "copy")


def _is_replace(scoped: ScopedModule, callee: ast.expr) -> bool:
    if isinstance(callee, ast.Attribute):
        return (
            callee.attr == "replace" and scoped.origin(callee.value) in _REPLACE_MODULES
        )
    return scoped.origin(callee) in {f"{name}.replace" for name in _REPLACE_MODULES}


def _secret_rewrites(tree: ast.Module) -> list[ast.AST]:
    """``replace`` calls that set the secret, or set fields this walk cannot name."""
    scoped = ScopedModule(tree)
    return [
        node
        for node in scoped.nodes
        if isinstance(node, ast.Call)
        and _is_replace(scoped, node.func)
        and any(keyword.arg in {_SECRET_ATTRIBUTE, None} for keyword in node.keywords)
    ]


def test_no_code_rewrites_a_secret_with_replace() -> None:
    rewrites = [
        _where(path, node)
        for path in _modules()
        for node in _secret_rewrites(parse_module(path))
    ]

    assert rewrites == []


@pytest.mark.parametrize(
    "source",
    [
        "import dataclasses\ndataclasses.replace(ctx, client_secret='x')\n",
        "from dataclasses import replace\nreplace(ctx, client_secret='x')\n",
        "import dataclasses as dc\ndc.replace(ctx, client_secret='x')\n",
        "import dataclasses\ndataclasses.replace(ctx, **{'client_secret': 'x'})\n",
        "import dataclasses\ndataclasses.replace(ctx, **changes)\n",
        "import copy\ncopy.replace(ctx, client_secret='x')\n",
        "from copy import replace\nreplace(ctx, **changes)\n",
    ],
    ids=[
        "dataclasses",
        "imported",
        "aliased",
        "unpacked-literal",
        "unpacked-mapping",
        "copy",
        "copy-imported",
    ],
)
def test_the_guard_sees_a_secret_rewritten_with_replace(source: str) -> None:
    assert _secret_rewrites(ast.parse(source))


def test_the_guard_lets_replace_set_other_fields() -> None:
    source = "import dataclasses\ndataclasses.replace(ctx, environment='sand')\n"

    assert _secret_rewrites(ast.parse(source)) == []


@dataclasses.dataclass(frozen=True)
class _Owned:
    """A class only one module builds, within the modules it is guarded in."""

    type_name: str
    owner: pathlib.Path
    scope: pathlib.Path
    any_value_use: bool

    def sites(self, path: pathlib.Path) -> list[str]:
        if not self.any_value_use:
            return _constructions(path, self.type_name)
        tree = parse_module(path)
        return [_where(path, node) for node in _value_references(tree, self.type_name)]


_OWNED = [
    _Owned("CliContext", _CLI / "_app.py", _PACKAGE, any_value_use=True),
    _Owned(_SDK_CLIENT, _CLIENT_FACTORY_FILE, _CLI, any_value_use=False),
    _Owned("ClientSession", _CLIENT_FACTORY_FILE, _PACKAGE, any_value_use=False),
]
_EACH_OWNED = pytest.mark.parametrize(
    "owned", _OWNED, ids=[owned.type_name for owned in _OWNED]
)


@_EACH_OWNED
def test_only_its_owner_builds_an_owned_class(owned: _Owned) -> None:
    outside = [
        site
        for path in sorted(owned.scope.rglob("*.py"))
        if path != owned.owner
        for site in owned.sites(path)
    ]

    assert outside == []


@_EACH_OWNED
def test_the_guard_sees_the_owner_build_it_once(owned: _Owned) -> None:
    assert len(owned.sites(owned.owner)) == 1


def test_the_guard_sees_a_context_rebuilt_with_another_secret() -> None:
    source = "def f(ctx, s):\n    return CliContext(client_secret=s)\n"

    assert _value_references(ast.parse(source), "CliContext")


_LOOSE_MATERIAL = (
    Credential,
    CredentialEntry,
    CheckedTarget,
    AuthEndpoints,
    CachedToken,
    TokenSnapshot,
    LoginDestination,
)


def _loose_material(holder: type) -> list[str]:
    """Fields beside a prepared value that carry credential material of their own."""
    hints = typing.get_type_hints(holder)
    return [
        field.name
        for field in dataclasses.fields(holder)
        if hints[field.name] in _LOOSE_MATERIAL
        or _SECRET_ATTRIBUTE in field.name
        or (field.name != "prepared" and hints[field.name] is PreparedCredential)
    ]


def test_a_client_session_carries_its_credential_only_as_one_prepared_value() -> None:
    hints = typing.get_type_hints(ClientSession)

    assert hints["prepared"] is PreparedCredential
    assert _loose_material(ClientSession) == []


@pytest.mark.parametrize(
    "field_type", [Credential, CheckedTarget, PreparedCredential, str]
)
def test_the_guard_sees_a_session_pair_loose_material_with_the_prepared_value(
    field_type: type,
) -> None:
    name = "client_secret" if field_type is str else "other"
    holder = dataclasses.make_dataclass(
        "Mixed",
        [("prepared", PreparedCredential), (name, field_type)],
    )

    assert _loose_material(holder) == [name]


def test_the_producers_still_build_one(tmp_path: pathlib.Path) -> None:
    target = checked(tmp_path)

    assert target.entry == entry("sand")
    assert target.issuer is None
    assert target.require_login_server() is not None


@_EACH_GUARDED
def test_replace_builds_no_guarded_value(
    guarded: _Guarded, tmp_path: pathlib.Path
) -> None:
    value = guarded.make(tmp_path)

    with pytest.raises(TypeError):
        dataclasses.replace(value, proof=object())


@_EACH_GUARDED
@pytest.mark.parametrize("proof", [object(), Seal("made up")], ids=["object", "seal"])
def test_a_guarded_class_reached_through_an_instance_builds_nothing(
    guarded: _Guarded, tmp_path: pathlib.Path, proof: object
) -> None:
    value = guarded.make(tmp_path)
    fields = [getattr(value, field.name) for field in dataclasses.fields(value)]
    build: Any = type(value)

    with pytest.raises(TypeError):
        build(*fields, proof)


def test_the_issuer_check_takes_the_credential_with_its_read_whole() -> None:
    assert typing.get_type_hints(check_target)["read"] is CredentialRead
    assert (
        typing.get_type_hints(check_targets)["reads"] == typing.Iterable[CredentialRead]
    )


_ROWS = (TokenSnapshot, CachedToken)


def _mentions_a_row(hint: Any) -> bool:
    return hint in _ROWS or any(_mentions_a_row(arg) for arg in typing.get_args(hint))


def _row_parameters(function: Callable[..., Any]) -> list[str]:
    hints = typing.get_type_hints(function)
    hints.pop("return", None)
    return [name for name, hint in hints.items() if _mentions_a_row(hint)]


@pytest.mark.parametrize(
    "consumer",
    [prepare_credential, fallback_destination, choose_secret],
    ids=lambda f: f.__name__,
)
def test_a_consumer_of_a_checked_target_takes_no_row_of_its_own(
    consumer: Any,
) -> None:
    assert _row_parameters(consumer) == []


def _beside_a_snapshot(target: CheckedTarget, row: TokenSnapshot) -> None: ...


def _beside_a_token(
    target: CheckedTarget, row: typing.Optional[CachedToken]
) -> None: ...


@pytest.mark.parametrize(
    "consumer", [_beside_a_snapshot, _beside_a_token], ids=["snapshot", "token"]
)
def test_the_guard_sees_a_row_taken_beside_the_target(consumer: Any) -> None:
    assert _row_parameters(consumer) == ["row"]


@pytest.mark.parametrize(
    ("producer", "source"),
    [(refresh_commit, PreparedCredential), (login_commit, LoginDestination)],
    ids=["refresh", "login"],
)
def test_a_commit_is_derived_from_the_prepared_value_alone(
    producer: Any, source: type
) -> None:
    hints = typing.get_type_hints(producer)

    assert hints.pop("return") is TokenCommit
    assert list(hints.values()) == [source]

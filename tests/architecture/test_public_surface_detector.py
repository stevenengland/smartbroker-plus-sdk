"""The public-surface detector, exercised on source snippets.

Each case parses a few lines and checks what the detector behind
``test_tests_use_the_public_surface.py`` reports: every spelling of an internal
module it must catch, the public and plain-string spellings it must leave
alone, and the allowance and staleness bookkeeping the sweep relies on.
"""

import ast

import pytest

from tests.architecture._public_surface_detector import (
    PACKAGE,
    Reference,
    ToolAllowance,
    architecture_imports,
    internal_references,
    package_of,
    stale_entries,
    violations_of,
)
from tests.architecture._scoped_module import (
    ScopedModule,
)


def _parse(source: str) -> list[Reference]:
    return internal_references(ast.parse(source))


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
    assert [ref.module for ref in _parse(source)] == [f"{PACKAGE}.{module}"]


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
    assert package_of("tests/sandbox/mutating/test_oco.py") == "tests.sandbox.mutating"


def test_an_allowance_tolerates_its_modules_and_nothing_else() -> None:
    """An allowance names modules, never a whole file."""
    path = "tools/operator_tool.py"
    allowances = {
        path: ToolAllowance(
            modules=frozenset({"smartbroker_plus_sdk._allowed"}), reason="example"
        ),
    }
    found = {
        path: [
            Reference(1, "smartbroker_plus_sdk._allowed"),
            Reference(2, "smartbroker_plus_sdk._never_allowed"),
        ],
    }

    assert violations_of(found, allowances) == [
        f"{path}:2 smartbroker_plus_sdk._never_allowed"
    ]


def test_an_allowed_reference_that_is_gone_is_stale() -> None:
    listed = {"tests/x.py": frozenset({"smartbroker_plus_sdk._a"})}

    assert stale_entries(listed, {}) == ["tests/x.py smartbroker_plus_sdk._a"]

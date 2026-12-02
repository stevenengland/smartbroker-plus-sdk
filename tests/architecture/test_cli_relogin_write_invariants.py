"""The automatic re-login acts on the one write that stored its pair.

A logout while the browser is open must stop the command before its retry,
and only the write that stores the exchanged pair can tell. Were the pair
written twice, by the session's rotation hook during the exchange and again
afterwards, the second write could find a row a login recreated after the
first one found it gone, and the retry would run for a credential just
logged out. So the exchange runs on a client with no rotation hook, and the
factory writes the pair once and hands that write's outcome back; the error
handler writes nothing of its own except the session it persists at exit.

No public seam reaches the moment between two such writes, so the rule is
held here, on the source.
"""

import ast
import pathlib

from tests.architecture._ast_support import (
    called_name,
    parse_module,
)

_CLI = pathlib.Path(__file__).parents[2] / "src" / "smartbroker_plus_sdk" / "_cli"
_FACTORY = _CLI / "_client_factory.py"
_HANDLER = _CLI / "_error_handler.py"
_PERSIST = "persist_tokens"
_HOOK = "register_credentials_hook"
_RELOGIN = "log_in_again"
_EXIT_PERSISTENCE = "_persist_session_if_active"


def _functions(tree: ast.Module) -> dict[str, ast.FunctionDef]:
    return {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}


def _called(function: ast.FunctionDef) -> list[str]:
    return [
        name
        for node in ast.walk(function)
        if isinstance(node, ast.Call)
        for name in [called_name(node)]
        if name is not None
    ]


def _callers_of(tree: ast.Module, name: str) -> list[str]:
    return sorted(
        function.name
        for function in _functions(tree).values()
        if name in _called(function)
    )


def test_the_error_handler_persists_only_at_exit() -> None:
    assert _callers_of(parse_module(_HANDLER), _PERSIST) == [_EXIT_PERSISTENCE]


def test_the_relogin_writes_its_pair_once() -> None:
    relogin = _functions(parse_module(_FACTORY))[_RELOGIN]

    assert _called(relogin).count(_PERSIST) == 1


def test_only_a_command_client_gets_a_rotation_hook() -> None:
    assert _callers_of(parse_module(_FACTORY), _HOOK) == ["make_client"]


def test_the_guard_sees_a_relogin_that_persists_again() -> None:
    source = (
        f"def {_EXIT_PERSISTENCE}():\n"
        f"    factory.{_PERSIST}(session)\n"
        "def _reauth_oauth(session):\n"
        "    exchange_in_browser(ctx, session.client)\n"
        f"    if factory.{_PERSIST}(session) is GONE:\n"
        "        raise error\n"
    )

    assert _callers_of(ast.parse(source), _PERSIST) == [
        _EXIT_PERSISTENCE,
        "_reauth_oauth",
    ]

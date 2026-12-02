"""The CLI's browser login steps exist once, in ``_cli/_browser_exchange.py``.

``auth login`` and the automatic re-login after an ended session both
authorize in the browser and exchange the code. Only the shared function
takes those steps, so the two flows cannot drift apart in how they build the
authorize URL, wait for the code or exchange it; each passes in only what
differs.
"""

import ast
import pathlib

from tests.architecture._ast_support import (
    called_name,
    parse_module,
)

_CLI = pathlib.Path(__file__).parents[2] / "src" / "smartbroker_plus_sdk" / "_cli"
_OWNER = _CLI / "_browser_exchange.py"
_STEPS = frozenset(
    {
        "generate_code_challenge",
        "build_authorize_url",
        "wait_for_authorization_code",
        "exchange_authorization_code",
    }
)


def _steps_called(tree: ast.AST) -> list[str]:
    return [
        name
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        for name in [called_name(node)]
        if name in _STEPS
    ]


def test_no_other_cli_module_takes_a_browser_login_step() -> None:
    outside = {
        path.name: steps
        for path in sorted(_CLI.rglob("*.py"))
        if path != _OWNER
        for steps in [_steps_called(parse_module(path))]
        if steps
    }

    assert outside == {}


def test_the_shared_function_takes_each_step_once() -> None:
    assert sorted(_steps_called(parse_module(_OWNER))) == sorted(_STEPS)


def test_the_guard_sees_a_step_taken_elsewhere() -> None:
    source = (
        "def relogin(client, code):\n"
        "    code = wait_for_authorization_code(redirect_uri=r, state=s, auth_url=u)\n"
        "    client.exchange_authorization_code(code=code)\n"
    )

    assert _steps_called(ast.parse(source)) == [
        "wait_for_authorization_code",
        "exchange_authorization_code",
    ]

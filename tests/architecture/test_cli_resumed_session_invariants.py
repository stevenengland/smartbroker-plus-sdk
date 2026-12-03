"""A command retried after an automatic re-login resolves nothing again.

``make_client`` begins by handing a resumed session's client back, before any
other step, and the path that hands it back calls only an allow-listed few
steps, through any factory function it reaches. Resolving again could pick
another credential the active selection moved to, or a pair a concurrent
login wrote under the same key, while the browser was open. Stating the rule
by position and by allow-list catches a resolution step under any name, one
added later included. The resumption ends however the retry exits, so it
never outlives the command it was opened for.
"""

import ast
import pathlib

from tests.architecture._ast_support import (
    called_name,
    parse_module,
)

_FACTORY = (
    pathlib.Path(__file__).parents[2]
    / "src"
    / "smartbroker_plus_sdk"
    / "_cli"
    / "_client_factory.py"
)
_LOOKUP = "_resumed_session"
_RESUMED = "_resumed_client"
_HEAD = (
    f"resumed = {_LOOKUP}()\n"
    "if resumed is not None:\n"
    f"    return {_RESUMED}(resumed)\n"
)
_ALLOWED = frozenset({"get", "time", "near_end_notice", "echo"})


def _functions(tree: ast.Module) -> dict[str, ast.FunctionDef]:
    return {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}


def _called(function: ast.FunctionDef) -> list[str]:
    names = (
        called_name(node) for node in ast.walk(function) if isinstance(node, ast.Call)
    )
    return [name for name in names if name is not None]


def _without_docstring(function: ast.FunctionDef) -> list[ast.stmt]:
    body = function.body
    if ast.get_docstring(function) is not None:
        return body[1:]
    return body


def _resumes_first(make_client: ast.FunctionDef) -> bool:
    """Whether the body opens with the resumed lookup and its early return."""
    expected = [ast.dump(statement) for statement in ast.parse(_HEAD).body]
    opening = _without_docstring(make_client)[: len(expected)]
    return [ast.dump(statement) for statement in opening] == expected


def _steps_outside_allowed(tree: ast.Module, roots: tuple[str, ...]) -> list[str]:
    """Calls the resumed path makes beyond the allow-list.

    A call to another function of the same module is followed into it
    rather than judged by its name.
    """
    functions = _functions(tree)
    pending = list(roots)
    walked: set[str] = set()
    outside: list[str] = []
    while pending:
        name = pending.pop()
        if name in walked:
            continue
        walked.add(name)
        calls = _called(functions[name])
        pending.extend(called for called in calls if called in functions)
        outside.extend(
            called
            for called in calls
            if called not in functions and called not in _ALLOWED
        )
    return sorted(outside)


def _resets_in_finally(function: ast.FunctionDef) -> bool:
    return any(
        "reset"
        in [called_name(call) for call in ast.walk(final) if isinstance(call, ast.Call)]
        for node in ast.walk(function)
        if isinstance(node, ast.Try)
        for final in node.finalbody
    )


def test_make_client_hands_a_resumed_session_back_before_anything_else() -> None:
    make_client = _functions(parse_module(_FACTORY))["make_client"]

    assert _resumes_first(make_client)


def test_the_resumed_path_takes_only_allowed_steps() -> None:
    tree = parse_module(_FACTORY)

    assert _steps_outside_allowed(tree, (_LOOKUP, _RESUMED)) == []


def test_the_resumption_ends_however_the_retry_exits() -> None:
    resume_session = _functions(parse_module(_FACTORY))["resume_session"]

    assert _resets_in_finally(resume_session)


def test_the_guard_sees_a_step_taken_before_resuming() -> None:
    source = (
        "def make_client(ctx):\n"
        '    """Build it."""\n'
        "    view = read_cache_view(ctx)\n"
        f"    resumed = {_LOOKUP}()\n"
        "    if resumed is not None:\n"
        f"        return {_RESUMED}(resumed)\n"
    )
    make_client = _functions(ast.parse(source))["make_client"]

    assert not _resumes_first(make_client)


def test_the_guard_sees_the_resumed_path_read_a_row_through_a_helper() -> None:
    source = (
        f"def {_LOOKUP}():\n"
        "    return _active.get()\n"
        f"def {_RESUMED}(session):\n"
        "    _entry(session)\n"
        "    return session.client\n"
        "def _entry(session):\n"
        "    return read_cache_view(session.ctx).load(key_for(session))\n"
    )

    assert _steps_outside_allowed(ast.parse(source), (_LOOKUP, _RESUMED)) == [
        "key_for",
        "load",
        "read_cache_view",
    ]


def test_the_guard_sees_a_reset_that_an_exception_skips() -> None:
    source = (
        "def resume_session():\n"
        "    token = _resuming.set(True)\n"
        "    yield\n"
        "    _resuming.reset(token)\n"
    )
    resume_session = _functions(ast.parse(source))["resume_session"]

    assert not _resets_in_finally(resume_session)

"""Architecture invariant: text I/O outside ``src/`` names its codec.

``Path.read_text()``, ``Path.write_text()``, a text-mode ``open()`` and a
``subprocess`` helper in text mode all decode with whatever codec the locale
supplies when no ``encoding`` is given. This repository's sources and markdown
are UTF-8 and its platform matrix includes a runner whose locale is not, so the
locale's codec is never the intended one here.

Three decisions in the predicates below read as bugs unless they are stated.
An ``encoding`` whose value is itself a call — ``locale.getpreferredencoding()``
— counts as locale-bound, and so does an explicit ``encoding=None``: both name
the locale rather than a codec. And ``.open()`` is exempt on two shapes that
never touch a file, a receiver named ``webbrowser`` and an ``Ellipsis``
argument, the latter being how mockito spells a stubbed call.
"""

import ast
import pathlib
import subprocess
from typing import Optional

import pytest

from tests.architecture._ast_support import (  # private-import-allow: test-suite-internal helper
    parse_module,
)

_ROOT = pathlib.Path(__file__).parents[2]
_SWEPT_ROOTS = ("tests", "tools", "skills")
_TEXT_METHODS = frozenset({"read_text", "write_text"})
_SUBPROCESS_RUNNERS = frozenset({"run", "Popen", "check_output", "check_call", "call"})
_TEXT_MODE_FLAGS = ("text", "universal_newlines")
_NON_FILE_RECEIVERS = frozenset({"webbrowser"})


def _swept_modules() -> list[pathlib.Path]:
    """Every tracked Python source under the swept roots.

    Asking git rather than walking the directories drops pytest's scratch
    tree, the caches and every other untracked leftover at once, and by
    construction rather than by an exclusion this module has to keep in step
    with ``--basetemp``. ``tests/cli/_doc_sources.py`` sources the documented
    markdown the same way, for the same reason.
    """
    listed = subprocess.run(
        ["git", "ls-files", "--", *_SWEPT_ROOTS],
        cwd=_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    return sorted(
        _ROOT / line for line in listed.stdout.splitlines() if line.endswith(".py")
    )


def _keyword(node: ast.Call, name: str) -> Optional[ast.keyword]:
    """The keyword argument called ``name``, or ``None`` when it is absent."""
    return next((kw for kw in node.keywords if kw.arg == name), None)


def _is_literal(keyword: Optional[ast.keyword], expected: object) -> bool:
    """True when the keyword is present and its value is exactly ``expected``."""
    return (
        keyword is not None
        and isinstance(keyword.value, ast.Constant)
        and keyword.value.value is expected
    )


def _names_encoding(node: ast.Call) -> bool:
    """True when the call names a codec rather than deferring to the locale."""
    encoding = _keyword(node, "encoding")
    if encoding is None or _is_literal(encoding, None):
        return False
    return not isinstance(encoding.value, ast.Call)


def _mode_literal(node: ast.Call, position: int) -> Optional[str]:
    """The call's mode string, from the keyword or the positional slot."""
    keyword = _keyword(node, "mode")
    if keyword is None:
        value = node.args[position] if len(node.args) > position else None
    else:
        value = keyword.value
    if isinstance(value, ast.Constant) and isinstance(value.value, str):
        return value.value
    return None


def _names_error_handler(node: ast.Call) -> bool:
    """True when the call says what to do with bytes the codec cannot decode."""
    errors = _keyword(node, "errors")
    return errors is not None and not _is_literal(errors, None)


def _is_text_mode_subprocess(node: ast.Call) -> bool:
    """True when a subprocess decodes a child's output without pinning both ends.

    A pipe has two halves and ``encoding`` fixes only ours: the child still
    encodes with its own locale codec, so a strict decode of what it wrote
    turns a mismatch into a ``UnicodeDecodeError`` from inside
    ``subprocess.run`` rather than into mojibake the assertion can survive.
    ``errors`` is what restores that tolerance, so a text-mode call needs
    both. Nothing else in this module requires ``errors``: ``read_text``
    and ``open`` address a file whose bytes this repository writes.
    """
    if not any(_is_literal(_keyword(node, name), True) for name in _TEXT_MODE_FLAGS):
        return False
    return not (_names_encoding(node) and _names_error_handler(node))


def _is_binary_mode(mode: Optional[str]) -> bool:
    """True when a known mode string asks for bytes rather than text."""
    return mode is not None and "b" in mode


def _opens_a_file(node: ast.Call) -> bool:
    """False for the two ``open`` shapes in this tree that open no file."""
    receiver = node.func.value if isinstance(node.func, ast.Attribute) else None
    if isinstance(receiver, ast.Name) and receiver.id in _NON_FILE_RECEIVERS:
        return False
    return not any(
        isinstance(arg, ast.Constant) and arg.value is Ellipsis for arg in node.args
    )


def _opens_text_without_encoding(node: ast.Call, position: int) -> bool:
    """True when an ``open`` call would decode text with the locale's codec."""
    if not _opens_a_file(node):
        return False
    return not _is_binary_mode(_mode_literal(node, position)) and not _names_encoding(
        node
    )


def _locale_bound_by_name(node: ast.Call, name: str, mode_position: int) -> bool:
    """True when the call spelled ``name`` would follow the locale.

    ``mode_position`` is where the mode argument sits, which differs by call
    form: the builtin ``open(path, "w")`` carries it at index 1, while
    ``path.open("w")`` carries it at index 0.
    """
    if name in _TEXT_METHODS:
        return not _names_encoding(node)
    if name == "open":
        return _opens_text_without_encoding(node, mode_position)
    return name in _SUBPROCESS_RUNNERS and _is_text_mode_subprocess(node)


def _locale_bound_call(node: ast.Call) -> bool:
    """True when ``node`` is a call that would encode or decode with the locale."""
    if isinstance(node.func, ast.Attribute):
        return _locale_bound_by_name(node, node.func.attr, 0)
    if isinstance(node.func, ast.Name):
        return _locale_bound_by_name(node, node.func.id, 1)
    return False


def _locale_bound_lines(tree: ast.Module) -> list[int]:
    """Line numbers in ``tree`` of every call that would follow the locale."""
    return [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and _locale_bound_call(node)
    ]


def _offenders_in(path: pathlib.Path, root: pathlib.Path) -> list[str]:
    """Every locale-bound call in one module, as ``path:line`` under ``root``."""
    tree = parse_module(path)
    return [f"{path.relative_to(root)}:{line}" for line in _locale_bound_lines(tree)]


def _offenders() -> list[str]:
    """Every locale-bound call across the swept roots, gathered in one sweep."""
    found: list[str] = []
    for module in _swept_modules():
        found.extend(_offenders_in(module, _ROOT))
    return found


def test_no_module_follows_the_locale_for_text() -> None:
    offenders = _offenders()
    assert not offenders, (
        'text call without an explicit encoding found; name encoding="utf-8" '
        f"so the call decodes the same way on every platform: {offenders}"
    )


@pytest.mark.parametrize(
    "source",
    [
        pytest.param("p.read_text()\n", id="read-text-bare"),
        pytest.param("p.read_text(encoding=None)\n", id="read-text-explicit-none"),
        pytest.param(
            "p.read_text(encoding=locale.getpreferredencoding())\n",
            id="read-text-locale-codec",
        ),
        pytest.param("p.write_text(body)\n", id="write-text-bare"),
        pytest.param('open(path, "w")\n', id="builtin-open-text"),
        pytest.param("open(path)\n", id="builtin-open-default-mode"),
        pytest.param('p.open("w")\n', id="path-open-text"),
        pytest.param("p.open()\n", id="path-open-bare"),
        pytest.param("run(cmd, text=True)\n", id="subprocess-text"),
        pytest.param(
            "subprocess.run(cmd, universal_newlines=True)\n",
            id="subprocess-universal-newlines",
        ),
        pytest.param(
            'run(cmd, text=True, encoding="utf-8")\n',
            id="subprocess-encoded-without-error-handler",
        ),
        pytest.param(
            'run(cmd, text=True, encoding="utf-8", errors=None)\n',
            id="subprocess-explicit-none-error-handler",
        ),
        pytest.param(
            'run(cmd, text=True, errors="replace")\n',
            id="subprocess-error-handler-without-encoding",
        ),
    ],
)
def test_locale_bound_calls_are_detected(source: str) -> None:
    """Every call shape that would follow the locale has to trip the guard."""
    assert _locale_bound_lines(ast.parse(source))


@pytest.mark.parametrize(
    "source",
    [
        pytest.param('p.read_text(encoding="utf-8")\n', id="read-text-encoded"),
        pytest.param("p.read_text(encoding=_ENCODING)\n", id="read-text-named-codec"),
        pytest.param('p.write_text(body, encoding="utf-8")\n', id="write-text-encoded"),
        pytest.param('open(path, "rb")\n', id="builtin-open-binary"),
        pytest.param('open(path, mode="rb")\n', id="builtin-open-binary-keyword"),
        pytest.param('open(path, encoding="utf-8")\n', id="builtin-open-encoded"),
        pytest.param('p.open("rb")\n', id="path-open-binary"),
        pytest.param('p.open(encoding="utf-8")\n', id="path-open-encoded"),
        pytest.param(
            'run(cmd, text=True, encoding="utf-8", errors="replace")\n',
            id="subprocess-encoded-and-tolerant",
        ),
        pytest.param("run(cmd, capture_output=True)\n", id="subprocess-bytes"),
        pytest.param("webbrowser.open(url)\n", id="webbrowser-open"),
        pytest.param(
            "when(webbrowser).open(...).thenReturn(True)\n", id="mockito-stub"
        ),
    ],
)
def test_encoding_aware_calls_are_not_flagged(source: str) -> None:
    """A named encoding, a binary handle and a non-file open are all fine."""
    assert not _locale_bound_lines(ast.parse(source))


@pytest.mark.parametrize(
    "source",
    [
        pytest.param('CALL = "p.read_text()"\n', id="string-literal"),
        pytest.param(
            'def helper():\n    """Prefer p.read_text() over the bare form."""\n',
            id="docstring",
        ),
        pytest.param("# p.read_text()\n", id="comment"),
    ],
)
def test_quoted_call_text_is_not_flagged(source: str) -> None:
    """Text that merely looks like a call is what a line regex cannot survive."""
    assert not _locale_bound_lines(ast.parse(source))


def test_every_offending_call_is_reported_with_its_line() -> None:
    """The whole list, not the first entry, and each one located."""
    source = (
        "import subprocess\n"
        "a = p.read_text()\n"
        "b = p.write_text(body)\n"
        "c = subprocess.run(cmd, text=True)\n"
    )

    lines = _locale_bound_lines(ast.parse(source))

    assert lines == [2, 3, 4]


def test_offenders_are_reported_as_path_and_line(tmp_path: pathlib.Path) -> None:
    """A contributor is pointed at the call, not told that a count changed.

    The fixture keeps its offending call inside a function body. ``setup.cfg``
    runs pytest with ``--doctest-modules``, so every ``.py`` written under the
    scratch tree is imported by the next collection; a call at module level
    would execute there and fail the run with a ``NameError`` from a fixture.
    """
    module = tmp_path / "offending_module.py"
    module.write_text("def read(p):\n    return p.read_text()\n", encoding="utf-8")

    reported = _offenders_in(module, tmp_path)

    assert reported == ["offending_module.py:2"]


def test_the_sweep_reaches_the_modules_it_claims_to_cover() -> None:
    """An empty sweep would satisfy the invariant without checking anything."""
    swept = _swept_modules()

    assert pathlib.Path(__file__).resolve() in swept
    assert {path.relative_to(_ROOT).parts[0] for path in swept} == set(_SWEPT_ROOTS)


def test_untracked_scratch_files_are_not_swept() -> None:
    """pytest's scratch tree lives under ``tests/`` but is not its source."""
    scratch = [path for path in _swept_modules() if "test_temp" in path.parts]

    assert scratch == []

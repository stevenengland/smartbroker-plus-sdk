"""Harvest documented constructs out of the repository's own markdown.

The documentation contract treats prose as an executable specification. This
module finds the constructs; the test module decides whether they are true.
"""

import os
import pathlib
import re
import shlex
import subprocess
from typing import Iterator, Mapping, NamedTuple, Optional, Sequence

from typer._click import (  # private-import-allow: Typer vendors its own click
    core as typer_core,
)
from typer._click import (  # private-import-allow: Typer vendors its own click
    exceptions as typer_exceptions,
)
from typer.main import get_command

from smartbroker_plus_sdk._cli._app import (  # private-import-allow: parses documented commands against the real command tree
    app,
)

_LINK = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
_EXTERNAL = ("http://", "https://", "mailto:")
_ROOT = pathlib.Path(__file__).resolve().parents[2]
OWN_BLOB = "https://github.com/stevenengland/smartbroker-plus-sdk/blob/main/"

_ENCODING = "utf-8"
_EXECUTABLE = "sbplus"
_PROMPT = f"{_EXECUTABLE} "
_CONTINUATION = "\\"
_SHELL_TAIL = re.compile(r"\s+>|\s+2>")
_BACKTICKED = re.compile(r"`([^`]+)`")
_PIPE = re.compile(r"\\?\|")
_USAGE_NOTATION = re.compile(r"\s\[[^\]]*\]")
_ENV_ASSIGNMENTS = re.compile(r"^(?:[A-Z_][A-Z0-9_]*=\S*\s+)+")

_PYTHON_FENCE = "```python"
_FENCE = "```"
_CLIENT_CALL = re.compile(r"\bclient\.(\w+)\.(\w+)\(")

REMOVED_PARAMETERS = ("api_key",)
REMOVED_CLI_SPELLINGS = (
    "sbplus auth 2fa",
    "--2fa-token",
    "sbplus transactions",
    "--api-key",
    "SMARTBROKER_API_KEY",
)
_HISTORICAL_FILES = (
    pathlib.Path("CHANGELOG.md"),
    pathlib.Path("docs/upgrading_to_1_0.md"),
)
_HISTORICAL_TREES = (pathlib.Path("docs/decisions"),)

_PLACEHOLDERS = {
    "<portfolioId>": "portfolio-under-test",
    "<accountId>": "account-under-test",
    "<accountNumber>": "account-under-test",
    "<alias>": "alias-under-test",
    "<MODEL>": "limit",
    "<DIR>": "buy",
    "<UNITS>": "1",
}


class Link(NamedTuple):
    """A local markdown link, with where it was written.

    ``target`` is the path part as written, relative to ``path``, and empty for
    a link into the same file. ``fragment`` is the part after ``#``, empty when
    the link has none.
    """

    path: pathlib.Path
    line: int
    target: str
    fragment: str

    def destination(self) -> pathlib.Path:
        """Return the file or directory the link points at, resolved."""
        if not self.target:
            return self.path.resolve()
        return (self.path.parent / self.target).resolve()


def governed_files() -> list[pathlib.Path]:
    """Return every git-tracked markdown file.

    Tracked files, never a filesystem glob: the vendor documentation mirror
    under ``docs/api_official/_vendor/`` is gitignored, hydrated only on
    maintainer machines, and full of links to a website that was never
    committed here.

    Returns:
        Repository-relative paths, sorted.
    """
    listed = subprocess.run(
        ["git", "ls-files", "*.md"],
        capture_output=True,
        text=True,
        encoding=_ENCODING,
        check=True,
        errors="replace",
    )
    return sorted(pathlib.Path(name) for name in listed.stdout.split())


def is_historical_record(path: pathlib.Path) -> bool:
    """Report whether a document records the past rather than teaching the present.

    The changelog, the decision records and the upgrade guide name commands
    and spellings as they were when written; that is their job. They are
    exempt from the checks that hold a document to today's CLI and client,
    never from the link check.

    Args:
        path: A repository-relative markdown path.

    Returns:
        True for a historical record.
    """
    return path in _HISTORICAL_FILES or any(
        tree in path.parents for tree in _HISTORICAL_TREES
    )


def current_files() -> list[pathlib.Path]:
    """Return the governed files that describe the SDK as it is now."""
    return [path for path in governed_files() if not is_historical_record(path)]


def read_lines(path: pathlib.Path) -> list[str]:
    """Return the lines of a documentation file.

    The encoding is pinned rather than inherited: the repository's markdown
    is UTF-8 and full of em dashes and arrows, while a reader that follows
    the locale decodes it as cp1252 on Windows and as ASCII under a bare
    ``C`` locale, and fails.

    Args:
        path: The file to read.

    Returns:
        Its lines, newlines stripped.
    """
    return path.read_text(encoding=_ENCODING).splitlines()


def local_links() -> Iterator[Link]:
    """Yield every link to a path inside the repository, same-file links included."""
    for path in governed_files():
        yield from links_in(path)


def links_in(path: pathlib.Path) -> Iterator[Link]:
    """Yield the local links written in one markdown file.

    A link to this repository's own files on GitHub counts as local, rewritten
    relative to ``path``: the README spells its links that way because PyPI
    renders it outside the repository, and they must not rot unchecked. A
    link to a heading in the same file counts as local too. The fragment is
    kept apart from the path, so the path resolves on its own.

    Only inline ``[text](target)`` links written on one line are harvested.
    A reference-style link is not harvested, and a link title, an
    angle-bracket destination or parentheses inside the destination are not
    parsed, so such a link fails the path or fragment check instead of
    passing.

    Args:
        path: The markdown file to read.

    Yields:
        Each link to a path or heading inside the repository.
    """
    for number, line in enumerate(read_lines(path), 1):
        for match in _LINK.finditer(line):
            written, _, fragment = match.group(1).partition("#")
            target = _from_own_blob(written, path)
            if _is_local(target, fragment):
                yield Link(path, number, target, fragment)


def _from_own_blob(target: str, path: pathlib.Path) -> str:
    if not target.startswith(OWN_BLOB):
        return target
    in_repository = _ROOT / target.removeprefix(OWN_BLOB)
    return os.path.relpath(in_repository, path.resolve().parent)


def _is_local(target: str, fragment: str) -> bool:
    """True if a link names a path or a same-file heading in this repository."""
    if target.startswith(_EXTERNAL):
        return False
    return bool(target or fragment)


class Invocation(NamedTuple):
    """A documented ``sbplus`` command, with where it was written."""

    path: pathlib.Path
    line: int
    command: str


def invocations() -> Iterator[Invocation]:
    """Yield every ``sbplus`` command written in the governed markdown.

    A command is documented wherever it is readable as one: at the start of
    a line in a code block, inside backticks in prose or a table cell, and
    on either side of a pipeline. A reader copies all three.
    """
    for written in written_commands():
        for stage in _pipeline_stages(written.command):
            yield Invocation(written.path, written.line, stage)


def written_commands() -> Iterator[Invocation]:
    """Yield every documented ``sbplus`` command line as a reader copies it.

    Unlike :func:`invocations`, the command keeps its environment prefix,
    redirections and pipeline, so a test can judge how it is run. Historical
    records are skipped: they quote commands as they were.
    """
    for path in current_files():
        lines = read_lines(path)
        for index, line in enumerate(lines):
            for written in _commands_written_on(lines, index, line):
                yield Invocation(path, index + 1, written)


def _commands_written_on(
    lines: Sequence[str],
    index: int,
    line: str,
) -> Iterator[str]:
    """Yield the command texts one line carries, continuations joined."""
    if _is_command(line):
        yield _joined_from(lines, index)
        return
    for span in _BACKTICKED.findall(line):
        if _is_command(span):
            yield span.strip()


def _is_command(text: str) -> bool:
    """Report whether text runs the CLI, environment assignments aside."""
    return _without_env(text).startswith(_PROMPT)


def _without_env(text: str) -> str:
    """Drop the ``NAME=value`` assignments a shell command may lead with."""
    return _ENV_ASSIGNMENTS.sub("", text.strip())


def _pipeline_stages(command: str) -> Iterator[str]:
    """Yield each stage of a shell pipeline that invokes the CLI."""
    for stage in _PIPE.split(command):
        stripped = _without_env(stage)
        if stripped.startswith(_PROMPT):
            yield stripped


def _joined_from(lines: Sequence[str], start: int) -> str:
    """Join a command with the lines its backslash continuations pull in."""
    collected = []
    for line in lines[start:]:
        collected.append(line.strip().removesuffix(_CONTINUATION).strip())
        if not line.strip().endswith(_CONTINUATION):
            break
    return " ".join(collected)


def to_argv(command: str) -> list[str]:
    """Return the tokens Typer would see for a documented command.

    Args:
        command: One documented invocation, shell decorations included.
            A bracketed span such as ``[price flags]`` is usage notation
            rather than a token, and is dropped along with the shell tail.

    Returns:
        The argument list, program name dropped and placeholders substituted.
    """
    executable_only = _SHELL_TAIL.split(command)[0]
    runnable = _USAGE_NOTATION.sub("", executable_only.split(" #")[0])
    tokens = shlex.split(runnable)
    return [_PLACEHOLDERS.get(token, token) for token in tokens[1:]]


def parse(argv: Sequence[str]) -> None:
    """Parse ``argv`` against the real command tree.

    Parsing only: no command callback ever runs, because a live invocation
    from a machine with a warm token cache reaches the vendor API.

    Args:
        argv: The tokens a documented command would pass to Typer.

    Raises:
        UsageError: If the command, an option or an argument does not exist,
            or tokens are left over. Three things are not errors. A required
            option that declares an environment-variable fallback is one:
            the operator documentation instructs exporting it and omitting
            the flag. A command group named without a subcommand is
            another — prose refers to ``sbplus orders realtime`` as a family,
            and that is a real thing to write. An eager option that finishes
            the run cleanly, such as ``--version``, is the third: click runs
            its callback during parsing, and it exits with code 0.
    """
    command = get_command(app)
    tokens = list(argv)
    while True:
        if not tokens and getattr(command, "commands", None) is not None:
            return
        context = typer_core.Context(command, info_name=command.name)
        remainder = _parse_or_tolerate(command, context, tokens)
        if remainder is None:
            return
        children = getattr(command, "commands", None)
        if children is None:
            _reject_leftovers(remainder)
            return
        if not remainder:
            return
        command = _child_or_raise(children, remainder[0])
        tokens = list(remainder[1:])


def _parse_or_tolerate(
    command: typer_core.Command,
    context: typer_core.Context,
    tokens: Sequence[str],
) -> Optional[list[str]]:
    """Parse one level, returning the remainder or ``None`` if tolerated."""
    try:
        command.parse_args(context, list(tokens))
    except typer_exceptions.MissingParameter as missing:
        if missing.param is None or not missing.param.envvar:
            raise
        return None
    except typer_exceptions.Exit as finished:
        if finished.exit_code != 0:
            raise
        return None
    return _remainder_of(context)


def _remainder_of(context: typer_core.Context) -> list[str]:
    """Return the tokens a group left for its subcommand.

    A group moves the subcommand name out of the remaining arguments
    during ``parse_args``, so both lists are read only once parsing has
    run. Click 8.2 renamed that holding list to ``_protected_args`` and
    kept ``protected_args`` as a deprecated alias due for removal in
    Click 9.0, so the private spelling is tried first and the alias only
    covers a click old enough to lack it.
    """
    protected = getattr(context, "_protected_args", None)
    if protected is None:
        protected = getattr(context, "protected_args", [])
    return [*protected, *context.args]


def _reject_leftovers(remainder: Sequence[str]) -> None:
    """Raise if a leaf command was handed tokens it cannot take."""
    if remainder:
        raise typer_exceptions.UsageError(
            f"Got unexpected extra arguments ({' '.join(remainder)})"
        )


def _child_or_raise(
    children: Mapping[str, typer_core.Command],
    name: str,
) -> typer_core.Command:
    """Return the named subcommand, or raise the way Click would."""
    child = children.get(name)
    if child is None:
        raise typer_exceptions.UsageError(f"No such command '{name}'.")
    return child


class PythonBlock(NamedTuple):
    """A fenced Python snippet, with where it was written."""

    path: pathlib.Path
    line: int
    source: str


class ClientCall(NamedTuple):
    """A documented ``client.<resource>.<method>()`` call."""

    path: pathlib.Path
    line: int
    resource: str
    method: str


def python_blocks() -> Iterator[PythonBlock]:
    """Yield every fenced Python snippet in the governed markdown."""
    for path in governed_files():
        yield from _python_blocks_in(path)


def _python_blocks_in(path: pathlib.Path) -> Iterator[PythonBlock]:
    """Yield the fenced Python snippets written in one markdown file."""
    lines = read_lines(path)
    opened: Optional[int] = None
    for index, line in enumerate(lines):
        if opened is None:
            opened = index if line.strip() == _PYTHON_FENCE else None
        elif line.strip() == _FENCE:
            yield PythonBlock(path, opened + 1, "\n".join(lines[opened + 1 : index]))
            opened = None


def client_calls() -> Iterator[ClientCall]:
    """Yield every documented call on a client resource, history aside."""
    for path in current_files():
        yield from _client_calls_in(path)


def _client_calls_in(path: pathlib.Path) -> Iterator[ClientCall]:
    """Yield the documented client calls written in one markdown file."""
    for number, line in enumerate(read_lines(path), 1):
        for match in _CLIENT_CALL.finditer(line):
            yield ClientCall(path, number, match.group(1), match.group(2))


class RemovedUse(NamedTuple):
    """A documented use of a parameter or CLI spelling the SDK has removed."""

    path: pathlib.Path
    line: int
    parameter: str


def removed_parameter_uses() -> Iterator[RemovedUse]:
    """Yield every current example that still passes a removed parameter.

    Historical records are exempt: the upgrade guide shows the old call
    beside the new one.
    """
    for block in python_blocks():
        if is_historical_record(block.path):
            continue
        for offset, line in enumerate(block.source.splitlines()):
            yield from _removed_in(block, offset, line)


def _removed_in(
    block: PythonBlock,
    offset: int,
    line: str,
) -> Iterator[RemovedUse]:
    """Yield the removed parameters passed on one line of a snippet."""
    for parameter in REMOVED_PARAMETERS:
        if f"{parameter}=" in line:
            yield RemovedUse(block.path, block.line + offset + 1, parameter)


def removed_cli_uses() -> Iterator[RemovedUse]:
    """Yield every mention of a removed CLI spelling outside the historical records."""
    for path in current_files():
        yield from spellings_in(path, REMOVED_CLI_SPELLINGS)


def spellings_in(
    path: pathlib.Path,
    spellings: Sequence[str],
) -> Iterator[RemovedUse]:
    """Yield each of ``spellings`` written in one markdown file."""
    for number, line in enumerate(read_lines(path), 1):
        for spelling in spellings:
            if spelling in line:
                yield RemovedUse(path, number, spelling)

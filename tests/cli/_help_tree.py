"""Read the CLI's command tree off its rendered ``--help``, as a user sees it.

The command tree is internal; its help output is not. These helpers parse
the Rich panels Typer renders — ``Commands``, ``Arguments`` — and the
``Usage:`` line, so a sweep over every command needs nothing but the public
entry point. Run the CLI wide (the harness sets ``COLUMNS=300``) so a row
is never wrapped mid-name. The panels are read in every glyph set Rich
draws (see ``tests/cli/_box_glyphs.py``).
"""

from __future__ import annotations

import itertools
import re
from typing import Callable, Iterator, NamedTuple, Optional

from tests.cli._box_glyphs import (
    PANEL_BOTTOM,
    PANEL_ROW,
    PANEL_TOP,
)

_USAGE = re.compile(r"Usage: (?P<usage>.+)$", re.MULTILINE)
_OPTIONS_MARKER = "[OPTIONS]"
_GROUP_TAIL = ("COMMAND", "[ARGS]...")

HelpFor = Callable[[list[str]], str]
"""Returns the ``--help`` output of the command at a path, e.g. ``["orders"]``."""


class ListedCommand(NamedTuple):
    """One row of a ``Commands`` panel."""

    name: str
    help: str


def panel_rows(help_output: str, title: str) -> list[str]:
    """The text rows of the panel called ``title``, borders stripped."""
    return [body for panel, body in _panel_bodies(help_output) if panel == title]


def _panel_bodies(help_output: str) -> Iterator[tuple[str, str]]:
    """Every panel row's text, paired with the title of the panel it sits in."""
    panel: Optional[str] = None
    for line in help_output.splitlines():
        stripped = line.strip()
        panel = _open_panel(stripped, panel)
        row = PANEL_ROW.match(stripped)
        if panel is not None and row is not None:
            yield panel, row.group("body")


def _open_panel(line: str, current: Optional[str]) -> Optional[str]:
    """The title of the panel open after ``line``, given the one open before."""
    top = PANEL_TOP.match(line)
    if top is not None:
        return top.group("title")
    if PANEL_BOTTOM.match(line):
        return None
    return current


def listed_commands(help_output: str) -> list[ListedCommand]:
    """The subcommands a group's help lists, with their one-line help."""
    commands: list[ListedCommand] = []
    for row in panel_rows(help_output, "Commands"):
        if not row or row[0].isspace():
            continue
        name, _, text = row.partition(" ")
        commands.append(ListedCommand(name, text.strip()))
    return commands


def _bare_metavar(token: str) -> str:
    """``[<alias>]`` -> ``alias``, ``{order_number}`` -> ``order_number``."""
    bare = token.strip("[]{}").removesuffix("...")
    if bare.startswith("<") and bare.endswith(">"):
        return bare[1:-1]
    return bare


def usage_positionals(help_output: str) -> list[str]:
    """The positional metavars the ``Usage:`` line shows after ``[OPTIONS]``.

    Typer decorates them by kind — ``{name}`` required, ``[<name>]``
    optional, ``{NAME...}`` variadic or custom — and the decoration is
    stripped, so the result is what the ``Arguments`` panel names.
    """
    match = _USAGE.search(help_output)
    if match is None:
        return []
    _, _, tail = match.group("usage").partition(_OPTIONS_MARKER)
    tokens = [token for token in tail.split() if token not in _GROUP_TAIL]
    return [_bare_metavar(token) for token in tokens]


def walk_leaves(
    help_for: HelpFor, path: list[str] | None = None
) -> Iterator[list[str]]:
    """Yield the path of every leaf command below ``path``.

    Args:
        help_for: Runs ``sbplus *path --help`` and returns its output.
        path: Where to start; the root by default.

    Yields:
        Each leaf command's path, depth first in help order.
    """
    current = path or []
    children = listed_commands(help_for(current))
    if not children:
        yield current
        return
    for child in children:
        yield from walk_leaves(help_for, [*current, child.name])


def option_help(help_output: str, option: str) -> str:
    """The help text of ``option`` in the ``Options`` panel, rows rejoined.

    Args:
        help_output: A command's ``--help`` output.
        option: The long spelling, e.g. ``"--non-interactive"``.

    Returns:
        The option's row and its continuation rows as one run of words,
        or an empty string when the panel has no such option.
    """
    rows = panel_rows(help_output, "Options")
    start = next(
        (index for index, row in enumerate(rows) if _names_option(row, option)),
        None,
    )
    if start is None:
        return ""
    continuation = itertools.takewhile(_is_continuation, rows[start + 1 :])
    return " ".join(" ".join([rows[start], *continuation]).split())


def _names_option(row: str, option: str) -> bool:
    return row == option or row.startswith(f"{option} ")


def _is_continuation(row: str) -> bool:
    return row[:1].isspace()

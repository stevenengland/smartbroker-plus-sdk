"""Shared source loading for the architecture invariants.

Every invariant in this package answers its question by parsing source rather
than importing it. They all need the same two things from a read, and both are
easy to forget one file at a time: the codec has to be named, because the
locale's is wrong on half the platform matrix, and the parse has to carry the
file name, because a ``SyntaxError`` from ``ast.parse`` otherwise reports
``<unknown>`` and leaves the reader with no way to find the module that broke.
"""

import ast
import pathlib


def parse_module(path: pathlib.Path) -> ast.Module:
    """Parse ``path`` as UTF-8, naming it so a syntax error points at the file."""
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

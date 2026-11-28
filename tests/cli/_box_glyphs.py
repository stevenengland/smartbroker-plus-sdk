"""Read Rich's box drawing whichever glyph set the console chose.

Rich draws panels ``ROUNDED`` (``╭ ╰ │``) and table headers ``HEAVY_HEAD``
(``┃``) on a modern terminal, but swaps both for ``SQUARE`` (``┌ └ │``)
when it detects a legacy Windows console — which it does under pytest's
capture on a Windows runner — and for ASCII (``+ |``) on a stream that
cannot encode the box characters. A test that parses a box accepts all of
them, so it pins the content rather than the platform's glyphs.
"""

from __future__ import annotations

import re

PANEL_TOP = re.compile(r"^[╭┌+][─-] (?P<title>.+?) [─-]")
"""A panel's top border, capturing its title."""

PANEL_BOTTOM = re.compile(r"^[╰└+][─-]")
"""A panel's bottom border."""

PANEL_ROW = re.compile(r"^[│|] (?P<body>.*?)\s*[│|]$")
"""One text row inside a panel, capturing it without its borders."""

_VERTICAL_RULE = re.compile(r"[│┃|]")


def has_vertical_rule(line: str) -> bool:
    """Whether ``line`` is a table row: it carries a cell separator."""
    return _VERTICAL_RULE.search(line) is not None


def cells(line: str) -> list[str]:
    """Split a table row on its vertical rules, light or heavy.

    Returns:
        Every cell stripped, the empty ones outside the outer border kept,
        so a column index is the same on the header and on a body row.
    """
    return [cell.strip() for cell in _VERTICAL_RULE.split(line)]


def header_cells(output: str) -> list[str]:
    """The non-empty cells of the first table row in ``output``: the header.

    Rich draws the header heavy (``┃``) and the body light (``│``) only
    with the default glyphs; the legacy set draws both light, so the header
    is found by position — the first row with a rule — not by its glyph.
    """
    header = next(line for line in output.splitlines() if has_vertical_rule(line))
    return [cell for cell in cells(header) if cell]

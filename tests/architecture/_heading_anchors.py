"""The anchors GitHub gives the headings of one markdown file.

GitHub slugs the rendered text of each heading the way github-slugger does,
and finds headings by CommonMark's block rules. This module models a subset
of both: top-level ATX headings, code spans in their text, fences (indented
ones included), HTML comment blocks and HTML blocks that end at a blank line.

Setext headings and headings inside block quotes or list items make no
anchor, so a link to one fails the link check. Heading markup the model
cannot render, such as emphasis, links, entities, inline HTML or escapes,
raises ``ValueError`` rather than yield a guessed anchor. So do the HTML
blocks that end at a marker rather than a blank line, and a fence closer whose
indentation only the unmodelled container around the fence can settle.
"""

import dataclasses
import functools
import re
import unicodedata
from typing import Callable, Iterable, Iterator, Optional

_ATX = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*?))?[ \t]*$")
_CLOSING_SEQUENCE = re.compile(r"(?:^|[ \t]+)#+$")
_FENCE_OPENER = re.compile(r"^(`{3,}|~{3,})(.*)$")
_LISTED_FENCE = re.compile(r"^\s*(?:[-*+]|\d+[.)])[ \t]+(?:`{3}|~{3})")
_COMMENT_OPENER = re.compile(r"^ {0,3}<!--")
_HTML_BLOCK_OPENER = re.compile(r"^ {0,3}</?[A-Za-z]")
_UNMODELLED_HTML_BLOCK = re.compile(
    r"^ {0,3}<(?:\?|![A-Za-z]|!\[CDATA\[|(?:script|pre|style|textarea)(?:[ \t>]|$))",
    re.IGNORECASE,
)
_BLOCK_TAG = re.compile(
    r"^ {0,3}</?(?:address|article|aside|base|basefont|blockquote|body|caption"
    r"|center|col|colgroup|dd|details|dialog|dir|div|dl|dt|fieldset|figcaption"
    r"|figure|footer|form|frame|frameset|h[1-6]|head|header|hr|html|iframe"
    r"|legend|li|link|main|menu|menuitem|nav|noframes|ol|optgroup|option|p"
    r"|param|section|source|summary|table|tbody|td|tfoot|th|thead|title|tr"
    r"|track|ul)(?:[ \t>]|/>|$)",
    re.IGNORECASE,
)
_UNRENDERED = re.compile(
    r"[*\\\[\]]|~~|<[A-Za-z/!?]|&(?:#[0-9]+|#[xX][0-9a-fA-F]+|[A-Za-z][A-Za-z0-9]*);"
)
_COMMENT_CLOSER = "-->"
_KEPT_CATEGORIES = ("Nd", "Nl", "Pc")

_Closer = Callable[[str], bool]


def anchors_of(lines: Iterable[str]) -> frozenset[str]:
    """Return the anchors GitHub gives the headings in ``lines``.

    Args:
        lines: The lines of one markdown file, newlines stripped.

    Returns:
        Every heading anchor, a repeated heading numbered as GitHub numbers it.

    Raises:
        ValueError: If a heading, fence or HTML block falls outside the model.
    """
    occurrences: dict[str, int] = {}
    for text in _heading_texts(lines):
        base = _slug(text)
        slug = base
        while slug in occurrences:
            occurrences[base] += 1
            slug = f"{base}-{occurrences[base]}"
        occurrences[slug] = 0
    return frozenset(occurrences)


def _heading_texts(lines: Iterable[str]) -> Iterator[str]:
    """Yield the rendered text of each heading GitHub would render."""
    scanner = _BlockScanner()
    for line in lines:
        text = scanner.heading_text(line)
        if text is not None:
            yield text


@dataclasses.dataclass
class _BlockScanner:
    """Track the open block as the test that recognises its last line."""

    closes_block: Optional[_Closer] = None
    in_paragraph: bool = False

    def heading_text(self, line: str) -> Optional[str]:
        """Return the rendered text if ``line`` is a heading GitHub renders."""
        hidden = self._hidden(line)
        text = None if hidden else _heading_text_of(line)
        self.in_paragraph = (
            not hidden
            and text is None
            and bool(line.strip())
            and not _COMMENT_OPENER.match(line)
        )
        return text

    def _hidden(self, line: str) -> bool:
        if self.closes_block is not None:
            if self.closes_block(line):
                self.closes_block = None
            return True
        self.closes_block = _block_opened_by(line, self.in_paragraph)
        return self.closes_block is not None


def _block_opened_by(line: str, in_paragraph: bool) -> Optional[_Closer]:
    """Return the closing test of the block ``line`` opens, or ``None``."""
    fence = _fence_opened_by(line)
    if fence is not None:
        return functools.partial(_closes_fence, fence, _indent_of(line))
    comment = _COMMENT_OPENER.match(line)
    if comment is not None:
        stays_open = _COMMENT_CLOSER not in line[comment.end() :]
        return _closes_comment if stays_open else None
    if _opens_html_block(line, in_paragraph):
        return _is_blank
    return None


def _closes_comment(line: str) -> bool:
    return _COMMENT_CLOSER in line


def _is_blank(line: str) -> bool:
    return not line.strip()


def _closes_fence(fence: str, fence_indent: int, line: str) -> bool:
    """Report whether a line closes the fence ``fence`` opened at ``fence_indent``.

    A closer sits at most three spaces past the column of the container that
    holds the fence. That column lies between the opener's indentation and three
    spaces less, so only some indentations settle the question without it.
    """
    closer = f"{re.escape(fence[0])}{{{len(fence)},}}"
    if re.fullmatch(closer, line.strip()) is None:
        return False
    indent = _indent_of(line)
    if indent > fence_indent + 3:
        return False
    if "\t" not in line[:indent] and fence_indent <= indent <= max(fence_indent, 3):
        return True
    raise ValueError(f"fence closer indentation is outside the anchor model: {line!r}")


def _indent_of(line: str) -> int:
    return len(line) - len(line.lstrip())


def _fence_opened_by(line: str) -> Optional[str]:
    """Return the fence run a line opens, or ``None``."""
    if _LISTED_FENCE.match(line):
        raise ValueError(
            f"fence after a list marker is outside the anchor model: {line!r}"
        )
    opener = _FENCE_OPENER.match(line.lstrip())
    if opener is None:
        return None
    run, info = opener.groups()
    if run[0] == "`" and "`" in info:
        return None
    return run


def _opens_html_block(line: str, in_paragraph: bool) -> bool:
    """Report whether a line opens an HTML block that ends at a blank line.

    A block-level tag opens one anywhere; any other tag cannot interrupt a
    paragraph.
    """
    if _UNMODELLED_HTML_BLOCK.match(line):
        raise ValueError(f"HTML block is outside the anchor model: {line!r}")
    if _BLOCK_TAG.match(line):
        return True
    return not in_paragraph and _HTML_BLOCK_OPENER.match(line) is not None


def _heading_text_of(line: str) -> Optional[str]:
    """Return the rendered text of an ATX heading line, or ``None``."""
    heading = _ATX.match(line)
    if heading is None:
        return None
    text = _CLOSING_SEQUENCE.sub("", (heading.group(2) or "").strip()).rstrip()
    return _rendered(text, line)


def _rendered(text: str, line: str) -> str:
    """Reduce heading source to its rendered text, code spans made literal."""
    parts = []
    position = 0
    while position < len(text):
        if text[position] != "`":
            end = text.find("`", position)
            end = len(text) if end < 0 else end
            parts.append(_plain(text[position:end], line))
            position = end
            continue
        run_end = len(text) - len(text[position:].lstrip("`"))
        content, position = _code_span(text, position, run_end - position)
        parts.append(content)
    return "".join(parts)


def _code_span(text: str, start: int, run: int) -> tuple[str, int]:
    """Return a code span's content and where it ends, or the bare backticks."""
    closer = re.compile(f"(?<!`)`{{{run}}}(?!`)")
    found = closer.search(text, start + run)
    if found is None:
        return "`" * run, start + run
    content = text[start + run : found.start()]
    if content.startswith(" ") and content.endswith(" ") and content.strip(" "):
        content = content[1:-1]
    return content, found.end()


def _plain(segment: str, line: str) -> str:
    """Return text outside a code span, refusing markup the model does not render."""
    if _UNRENDERED.search(segment) or not _underscores_are_intraword(segment):
        raise ValueError(f"heading markup is outside the anchor model: {line!r}")
    return segment


def _underscores_are_intraword(segment: str) -> bool:
    """Report whether every ``_`` sits between two letters or digits."""
    return all(
        0 < index < len(segment) - 1
        and segment[index - 1].isalnum()
        and segment[index + 1].isalnum()
        for index, character in enumerate(segment)
        if character == "_"
    )


def _slug(text: str) -> str:
    """Slug rendered heading text by github-slugger's character policy."""
    kept = "".join(
        character
        for character in text.lower()
        if character in "- " or _is_kept(unicodedata.category(character))
    )
    return kept.replace(" ", "-")


def _is_kept(category: str) -> bool:
    return category[0] in "LM" or category in _KEPT_CATEGORIES

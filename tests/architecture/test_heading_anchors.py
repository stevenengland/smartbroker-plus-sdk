"""GitHub heading anchors, computed from markdown lines.

The link check compares a ``#fragment`` with these anchors, so each case
pins one of GitHub's rules: how a heading becomes a slug, how a repeated
heading is numbered, and which heading-like lines make no anchor at all.
"""

import pytest

from tests.architecture._heading_anchors import anchors_of


@pytest.mark.parametrize(
    ("heading", "anchor"),
    [
        pytest.param(
            "## Scanning the whole history", "scanning-the-whole-history", id="plain"
        ),
        pytest.param("# Title", "title", id="level-one"),
        pytest.param("###### Six", "six", id="level-six"),
        pytest.param(
            "## Observed positions paging — measured on production",
            "observed-positions-paging--measured-on-production",
            id="em-dash-double-hyphen",
        ),
        pytest.param(
            "## Commit & Branch Conventions",
            "commit--branch-conventions",
            id="ampersand-double-hyphen",
        ),
        pytest.param(
            "## Stale Refresh Token (`invalid_grant`)",
            "stale-refresh-token-invalid_grant",
            id="inline-code-and-underscore",
        ),
        pytest.param(
            "### 2. It returns `Optional[str]`, never an empty string",
            "2-it-returns-optionalstr-never-an-empty-string",
            id="punctuation",
        ),
        pytest.param(
            '## "No authorization server is stored with the cached login of …"',
            "no-authorization-server-is-stored-with-the-cached-login-of-",
            id="quotes-and-ellipsis",
        ),
        pytest.param("## Closing hashes ##", "closing-hashes", id="closing-sequence"),
        pytest.param("## Issue (#898)", "issue-898", id="hash-inside-text"),
        pytest.param("  ## Indented", "indented", id="up-to-three-spaces"),
        pytest.param("## Über uns", "über-uns", id="precomposed-letter"),
        pytest.param("## U\u0308ber uns", "u\u0308ber-uns", id="combining-mark-kept"),
        pytest.param("## 日本語の見出し", "日本語の見出し", id="non-latin-letters"),
        pytest.param("## Launch 🚀 day", "launch--day", id="emoji-removed"),
        pytest.param("## a\u203fb", "a\u203fb", id="connector-punctuation-kept"),
        pytest.param("## Area m²", "area-m", id="other-number-removed"),
        pytest.param(
            "## SBP_LOG environment variable",
            "sbp_log-environment-variable",
            id="intraword-underscore",
        ),
        pytest.param(
            "## Use `_private` and `<tag>`",
            "use-_private-and-tag",
            id="code-span-content-is-literal",
        ),
        pytest.param("## The `` a`b `` span", "the-ab-span", id="double-backtick-span"),
    ],
)
def test_a_heading_becomes_its_github_anchor(heading: str, anchor: str) -> None:
    """GitHub lower-cases, drops punctuation and turns each space into a hyphen."""
    assert anchors_of([heading]) == {anchor}


@pytest.mark.parametrize(
    "line",
    [
        pytest.param("#NoSpace", id="no-space"),
        pytest.param("####### Seven", id="seven-hashes"),
        pytest.param("    # Four spaces", id="indented-code"),
        pytest.param("Plain text", id="prose"),
    ],
)
def test_a_line_that_is_no_heading_makes_no_anchor(line: str) -> None:
    """Only an ATX heading makes an anchor."""
    assert anchors_of([line]) == frozenset()


@pytest.mark.parametrize(
    ("headings", "anchors"),
    [
        pytest.param(
            ["## Setup", "## Setup", "## Setup"],
            {"setup", "setup-1", "setup-2"},
            id="repeated",
        ),
        pytest.param(
            ["## Foo 1", "## Foo", "## Foo"],
            {"foo-1", "foo", "foo-2"},
            id="suffix-skips-an-earlier-anchor",
        ),
        pytest.param(
            ["## Foo", "## Foo", "## Foo 1"],
            {"foo", "foo-1", "foo-1-1"},
            id="later-heading-skips-a-suffix",
        ),
    ],
)
def test_a_repeated_heading_gets_a_suffix_that_never_collides(
    headings: list[str], anchors: set[str]
) -> None:
    """A repeated heading is numbered, and the number skips any anchor already taken."""
    assert anchors_of(headings) == anchors


@pytest.mark.parametrize(
    "lines",
    [
        pytest.param(["```bash", "# not a heading", "```"], id="backtick-fence"),
        pytest.param(["~~~", "# not a heading", "~~~"], id="tilde-fence"),
        pytest.param(
            ["1. Step", "   ```bash", "   # not a heading", "   ```"],
            id="list-item-fence",
        ),
        pytest.param(
            ["````markdown", "```", "# not a heading", "```", "````"],
            id="longer-fence-holds-a-shorter-one",
        ),
        pytest.param(
            ["```", "```python", "# not a heading", "```"],
            id="info-string-does-not-close",
        ),
        pytest.param(["<!--", "## not a heading", "-->"], id="comment-block"),
        pytest.param(["```", "<!--", "```"], id="comment-opener-inside-a-fence"),
        pytest.param(
            ["~~~", "    ~~~", "## not a heading", "~~~"],
            id="closer-indented-past-three-spaces-is-content",
        ),
    ],
)
def test_heading_like_text_in_a_fence_or_comment_makes_no_anchor(
    lines: list[str],
) -> None:
    """Text GitHub does not render as a heading makes no anchor."""
    assert anchors_of(lines) == frozenset()


@pytest.mark.parametrize(
    "lines",
    [
        pytest.param(["```bash", "# comment", "```", "## Shown"], id="after-a-fence"),
        pytest.param(["<!-- one line -->", "## Shown"], id="after-a-one-line-comment"),
        pytest.param(
            ["<!--", "## Hidden", "-->", "## Shown"], id="after-a-comment-block"
        ),
        pytest.param(
            ["Fixed #<!---->702 in the parser", "## Shown"],
            id="after-an-inline-comment",
        ),
        pytest.param(["```", "<!--", "```", "## Shown"], id="after-a-fenced-opener"),
    ],
)
def test_a_heading_after_a_fence_or_comment_still_makes_an_anchor(
    lines: list[str],
) -> None:
    """A closed fence or comment hides nothing after it."""
    assert anchors_of(lines) == {"shown"}


@pytest.mark.parametrize(
    "lines",
    [
        pytest.param(
            ["<details>", "## not a heading", "", "## Shown"], id="html-block"
        ),
        pytest.param(
            ["Text", "<alias> continues the paragraph", "## Shown"],
            id="tag-inside-a-paragraph",
        ),
        pytest.param(
            ["Text", "<div>", "## not a heading", "", "## Shown"],
            id="block-tag-interrupts-a-paragraph",
        ),
        pytest.param(
            ["## Shown", "<alias>", "## not a heading"],
            id="tag-after-a-heading-opens-a-block",
        ),
        pytest.param(
            ["```foo`bar", "## Shown"], id="backtick-in-info-string-is-no-fence"
        ),
    ],
)
def test_html_blocks_and_false_fences_follow_commonmark(lines: list[str]) -> None:
    """An HTML block hides its lines until a blank line, and a false fence hides nothing."""
    assert anchors_of(lines) == {"shown"}


@pytest.mark.parametrize(
    "lines",
    [
        pytest.param(["Setup", "=====", "", "Usage", "-----"], id="setext"),
        pytest.param(["> ## Quoted"], id="block-quote"),
        pytest.param(["- ## Listed"], id="list-item"),
        pytest.param(["---", "name: Bug report", "---"], id="front-matter"),
    ],
)
def test_a_heading_the_model_leaves_out_makes_no_anchor(lines: list[str]) -> None:
    """Left-out headings make no anchor, so a link to one fails loudly."""
    assert anchors_of(lines) == frozenset()


@pytest.mark.parametrize(
    "line",
    [
        pytest.param("## _Setup_", id="underscore-emphasis"),
        pytest.param("## *Setup*", id="star-emphasis"),
        pytest.param("## See [the guide](guide.md)", id="link"),
        pytest.param("## ![logo](logo.png)", id="image"),
        pytest.param("## Fish &amp; chips", id="named-entity"),
        pytest.param("## Fish &#38; chips", id="numeric-reference"),
        pytest.param("## Old <b>bold</b>", id="inline-html"),
        pytest.param(r"## Not \*emphasis\*", id="backslash-escape"),
        pytest.param("## ~~Retired~~", id="strikethrough"),
        pytest.param("- ```bash", id="fence-after-a-list-marker"),
        pytest.param("<pre>", id="html-block-ending-at-a-closing-tag"),
        pytest.param("<?php", id="processing-instruction"),
        pytest.param("<!DOCTYPE html>", id="declaration"),
        pytest.param("<![CDATA[", id="cdata"),
    ],
)
def test_markup_outside_the_model_is_refused(line: str) -> None:
    """Markup the model does not render raises instead of yielding a guessed anchor."""
    with pytest.raises(ValueError, match="anchor model"):
        anchors_of([line])


@pytest.mark.parametrize(
    "lines",
    [
        pytest.param(["  ```", "```"], id="closer-indented-less-than-its-opener"),
        pytest.param(["    ```", "      ```"], id="closer-past-a-deep-opener"),
    ],
)
def test_a_fence_closer_whose_container_decides_is_refused(lines: list[str]) -> None:
    """A closer whose meaning hangs on an unmodelled container raises."""
    with pytest.raises(ValueError, match="anchor model"):
        anchors_of(lines)

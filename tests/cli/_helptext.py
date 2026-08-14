"""Normalise the line breaks Rich inserts into rendered CLI help.

Help panels are wrapped to the terminal width, so a phrase or an identifier
that a test asserts on can arrive split across two lines. Asserting on the
raw text makes the assertion depend on the panel width rather than on the
help text itself.
"""


def rewrapped(helptext: str) -> str:
    """Join the wrapped lines, so a phrase reads as one run of words."""
    return " ".join(helptext.split())


def unwrapped(helptext: str) -> str:
    """Drop every space, so a wrapped identifier is still one token."""
    return "".join(helptext.split())

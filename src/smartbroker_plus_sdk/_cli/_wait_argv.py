"""Argv rewrite that gives ``--wait`` an optional value.

Typer (and Click beneath it) cannot express an option whose value may be
omitted, so bare ``--wait`` is rewritten to ``--wait=<default>`` before
Typer parses the command line. The rewrite is a pure function over a
token list, applied at the invocation seam rather than inside a command
class, and it only touches tokens that follow the ``auth 2fa create``
subcommand path.
"""

from __future__ import annotations

from typing import Optional, Sequence

DEFAULT_WAIT_TIMEOUT = 300
WAIT_FLAG = "--wait"

_CREATE_SUBCOMMAND_PATH = ("auth", "2fa", "create")
_DEFAULTED_WAIT = f"{WAIT_FLAG}={DEFAULT_WAIT_TIMEOUT}"


def _subcommand_path_end(tokens: Sequence[str], path: Sequence[str]) -> Optional[int]:
    """Index just past the first contiguous occurrence of ``path``."""
    span = len(path)
    for start in range(len(tokens) - span + 1):
        if tuple(tokens[start : start + span]) == tuple(path):
            return start + span
    return None


def _is_bare_wait(token: str, following: Optional[str]) -> bool:
    """True if ``token`` is a ``--wait`` with no value of its own."""
    if token != WAIT_FLAG:
        return False
    return following is None or following.startswith("-")


def normalise_bare_wait(argv: Sequence[str]) -> list[str]:
    """Return ``argv`` with any bare ``--wait`` given the default timeout.

    Args:
        argv: The command-line tokens, excluding the program name.

    Returns:
        A new token list; ``--wait=N`` and ``--wait N`` are preserved, and
        tokens outside the ``auth 2fa create`` path are never rewritten.
    """
    tokens = list(argv)
    start = _subcommand_path_end(tokens, _CREATE_SUBCOMMAND_PATH)
    if start is None:
        return tokens
    tail = tokens[start:]
    followers: list[Optional[str]] = [*tail[1:], None]
    rewritten = [
        _DEFAULTED_WAIT if _is_bare_wait(token, follower) else token
        for token, follower in zip(tail, followers)
    ]
    return [*tokens[:start], *rewritten]

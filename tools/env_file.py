"""Literal reader for ``KEY=value`` environment files such as ``.env.sandbox``.

Shared by the sandbox test tier (``tests/sandbox/conftest.py``) and the
guarded sandbox launcher (``tools/sandbox_cli.py``) so both see the same
values for the same file. The tests import from ``tools`` rather than the
other way round: ``tools.env_file`` carries no private module segment, while
the sandbox conftest is a pytest plugin that mutates ``os.environ`` on import.

Nothing is expanded or unquoted. A ``$NAME`` stays as written, quotes stay
part of the value, and a Windows line ending or a UTF-8 byte-order mark is
dropped rather than kept. That is what separates this reader from sourcing
the file in a shell.
"""

from __future__ import annotations

from pathlib import Path

_ENCODING = "utf-8-sig"
_COMMENT = "#"
_SEPARATOR = "="


def read_env_file(path: Path) -> dict[str, str]:
    """Return the ``KEY=value`` pairs written in ``path``, taken literally.

    Blank lines and lines starting with ``#`` are skipped. Each other line is
    split at its first ``=``; key and value are stripped of surrounding
    whitespace. A line without ``=`` yields its text as a key with an empty
    value, and a key written twice keeps the later value.

    Args:
        path: The environment file to read.

    Returns:
        The pairs in file order.
    """
    result: dict[str, str] = {}
    for line in path.read_text(encoding=_ENCODING).splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(_COMMENT):
            continue
        key, _, val = stripped.partition(_SEPARATOR)
        result[key.strip()] = val.strip()
    return result

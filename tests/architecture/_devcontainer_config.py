"""Shared reader for the tracked dev container configuration.

``devcontainer.json`` is JSON with comments. Every architecture guard that asks
a question about it needs the same two things, and both are easy to get wrong
one file at a time: the ``//`` lines have to come out before ``json.loads``
sees them, and the codec has to be named, because the locale's is wrong on half
the platform matrix.
"""

import json
import pathlib
from typing import Any

REPO_ROOT = pathlib.Path(__file__).parents[2]
DEVCONTAINER_DIR = REPO_ROOT / ".devcontainer"


def strip_line_comments(text: str) -> str:
    """Drop whole-line ``//`` comments so the remainder is strict JSON."""
    kept = [line for line in text.splitlines() if not line.lstrip().startswith("//")]
    return "\n".join(kept)


def load_devcontainer_config() -> dict[str, Any]:
    """Return the parsed contents of ``.devcontainer/devcontainer.json``."""
    raw = (DEVCONTAINER_DIR / "devcontainer.json").read_text(encoding="utf-8")
    return json.loads(strip_line_comments(raw))

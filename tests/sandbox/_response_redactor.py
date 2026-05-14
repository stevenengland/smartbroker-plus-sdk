"""Pure redactor that scrubs identifier fields in parsed JSON to stable placeholders.

Driven by a declarative ``_redaction.toml`` config; ``redact`` is pure —
it returns a new structure and mutates neither argument.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Mapping, Union

JsonValue = Union[
    dict[str, "JsonValue"], list["JsonValue"], str, int, float, bool, None
]


def load_redaction_config(path: Path) -> dict[str, str]:
    """Load the ``[placeholders]`` table from a TOML redaction config.

    Args:
        path: Path to the TOML file (read in binary mode as required by tomllib).

    Returns:
        Mapping of field name to placeholder string.
    """
    with open(path, "rb") as f:
        data = tomllib.load(f)
    return data["placeholders"]


def redact(payload: JsonValue, config: Mapping[str, str]) -> JsonValue:
    """Recursively replace configured fields with stable placeholders.

    For a dict: if a key is in ``config``, replace its value with the
    placeholder (do not recurse into that value); otherwise recurse into
    the value. For a list: recurse into each item. For a scalar: return
    as-is.

    Args:
        payload: Parsed JSON value to redact.
        config: Mapping of field name to placeholder string.

    Returns:
        New structure with configured fields replaced; input not mutated.
    """
    if isinstance(payload, dict):
        return {
            key: config[key] if key in config else redact(value, config)
            for key, value in payload.items()
        }
    if isinstance(payload, list):
        return [redact(item, config) for item in payload]
    return payload

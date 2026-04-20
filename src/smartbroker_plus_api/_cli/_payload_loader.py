"""Payload loader — reads and validates JSON payloads from files."""

import json
from pathlib import Path
from typing import Optional

import typer

from smartbroker_plus_api._cli._output import print_error


def load_payload(path: str) -> dict[str, object]:
    """Load a JSON object from a file path.

    Args:
        path: Path to the JSON file.

    Returns:
        The parsed JSON object.

    Raises:
        typer.Exit: On missing file, bad JSON, or non-object JSON.
    """
    file_path = Path(path)
    if not file_path.exists():
        print_error(f"File not found: {path}")
        raise typer.Exit(1)
    try:
        raw = file_path.read_text(encoding="utf-8")
    except OSError as exc:
        print_error(f"Cannot read file: {exc}")
        raise typer.Exit(1)
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        print_error(f"Invalid JSON: {exc}")
        raise typer.Exit(1)
    if not isinstance(parsed, dict):
        print_error("JSON payload must be an object, not an array or scalar")
        raise typer.Exit(1)
    return parsed


def require_payload(path: Optional[str]) -> dict[str, object]:
    """Require a payload path and load it.

    Args:
        path: The payload file path, or None.

    Returns:
        The parsed JSON object.

    Raises:
        typer.Exit: If path is None or the file cannot be loaded.
    """
    if path is None:
        print_error("--payload is required")
        raise typer.Exit(1)
    return load_payload(path)

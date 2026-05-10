"""Payload loader — reads and validates JSON payloads from files."""

import json
import sys
from pathlib import Path
from typing import Optional

import typer

from smartbroker_plus_sdk._cli._not_configured_error import NotConfiguredError
from smartbroker_plus_sdk._cli._output import print_error

_MALFORMED_PAYLOAD_MSG = (
    "Payload missing 'orderData' key; pass the full calculate response."
)


def _read_raw(path: str) -> str:
    if path == "-":
        return sys.stdin.read()
    file_path = Path(path)
    if not file_path.exists():
        raise FileNotFoundError(path)
    return file_path.read_text(encoding="utf-8")


def load_payload(path: str) -> dict[str, object]:
    """Load a JSON object from a file path or stdin.

    Args:
        path: Path to the JSON file, or ``-`` to read from stdin.

    Returns:
        The parsed JSON object.

    Raises:
        typer.Exit: On missing file, bad JSON, or non-object JSON.
    """
    try:
        raw = _read_raw(path)
    except FileNotFoundError:
        print_error(f"File not found: {path}")
        raise typer.Exit(1)
    except OSError as exc:
        print_error(f"Cannot read: {exc}")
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


def extract_order_data(payload: dict[str, object]) -> dict[str, object]:
    """Extract the ``orderData`` dict from a calculate response payload.

    Args:
        payload: Parsed JSON object from a calculate response.

    Returns:
        The nested ``orderData`` dict.

    Raises:
        NotConfiguredError: When ``orderData`` is absent or not a dict.
    """
    order_data = payload.get("orderData")
    if not isinstance(order_data, dict):
        raise NotConfiguredError(_MALFORMED_PAYLOAD_MSG)
    return order_data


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

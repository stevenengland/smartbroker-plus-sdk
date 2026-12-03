"""Payload loader — reads and validates JSON payloads from files."""

import json
import sys
from pathlib import Path
from typing import NoReturn

import typer

from smartbroker_plus_sdk._cli._output import print_error

_MALFORMED_PAYLOAD_MSG = (
    "Payload missing 'orderData' key; pass the full calculate response."
)
_BAD_PAYLOAD_EXIT_CODE = 2


def _reject(message: str) -> NoReturn:
    """Report a bad payload and exit with the usage-error code."""
    print_error(message)
    raise typer.Exit(_BAD_PAYLOAD_EXIT_CODE)


def _read_raw(path: str) -> str:
    if path == "-":
        return sys.stdin.read()
    file_path = Path(path)
    if not file_path.exists():
        raise FileNotFoundError(path)
    return file_path.read_text(encoding="utf-8")


def load_payload(
    path: str,
) -> dict[str, object]:
    """Load a JSON object from a file path or stdin.

    Args:
        path: Path to the JSON file, or ``-`` to read from stdin.

    Returns:
        The parsed JSON object.

    Raises:
        typer.Exit: On a missing or unreadable file, bad JSON, or non-object JSON.
    """
    try:
        raw = _read_raw(path)
    except FileNotFoundError:
        _reject(f"File not found: {path}")
    except OSError as exc:
        # str(exc) quotes the file name through repr(), which doubles every
        # backslash of a Windows path; name it as the operator typed it.
        _reject(f"Cannot read: {path}: {exc.strerror or exc}")
    except UnicodeDecodeError as exc:
        _reject(f"Cannot read: {exc}")
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        _reject(f"Invalid JSON: {exc}")
    if not isinstance(parsed, dict):
        _reject("JSON payload must be an object, not an array or scalar")
    return parsed


def extract_order_data(payload: dict[str, object]) -> dict[str, object]:
    """Extract the ``orderData`` dict from a calculate response payload.

    Args:
        payload: Parsed JSON object from a calculate response.

    Returns:
        The nested ``orderData`` dict.

    Raises:
        typer.Exit: When ``orderData`` is absent or not a dict.
    """
    order_data = payload.get("orderData")
    if not isinstance(order_data, dict):
        _reject(_MALFORMED_PAYLOAD_MSG)
    return order_data

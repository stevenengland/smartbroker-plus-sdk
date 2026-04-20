"""Unit tests for the _payload_loader helper module (not CLI-surface tests)."""

import json
from pathlib import Path

import pytest
import typer

from smartbroker_plus_api._cli._payload_loader import load_payload, require_payload


def test_load_payload_happy(tmp_path: Path) -> None:
    payload_file = tmp_path / "payload.json"
    payload_file.write_text(json.dumps({"key": "value"}))
    result = load_payload(str(payload_file))
    assert result == {"key": "value"}


def test_load_payload_missing_file(tmp_path: Path) -> None:
    with pytest.raises(typer.Exit) as exc_info:
        load_payload(str(tmp_path / "missing.json"))
    assert exc_info.value.exit_code == 1


def test_load_payload_invalid_json(tmp_path: Path) -> None:
    payload_file = tmp_path / "bad.json"
    payload_file.write_text("not json!")
    with pytest.raises(typer.Exit) as exc_info:
        load_payload(str(payload_file))
    assert exc_info.value.exit_code == 1


def test_load_payload_array_not_object(tmp_path: Path) -> None:
    payload_file = tmp_path / "array.json"
    payload_file.write_text(json.dumps([1, 2, 3]))
    with pytest.raises(typer.Exit) as exc_info:
        load_payload(str(payload_file))
    assert exc_info.value.exit_code == 1


def test_require_payload_none() -> None:
    with pytest.raises(typer.Exit) as exc_info:
        require_payload(None)
    assert exc_info.value.exit_code == 1


def test_require_payload_with_path(tmp_path: Path) -> None:
    payload_file = tmp_path / "payload.json"
    payload_file.write_text(json.dumps({"key": "value"}))
    result = require_payload(str(payload_file))
    assert result == {"key": "value"}

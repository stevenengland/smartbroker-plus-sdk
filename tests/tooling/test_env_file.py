"""Tests for tools/env_file.py — the literal ``.env.sandbox`` reader.

The reader is shared by the sandbox test tier and the sandbox launcher, so
these tests pin the semantics both rely on: nothing is expanded, and the
line endings and byte-order mark an editor adds do not leak into values.
"""

from __future__ import annotations

from pathlib import Path

from tools.env_file import read_env_file


def _write(tmp_path: Path, content: bytes) -> Path:
    path = tmp_path / ".env.sandbox"
    path.write_bytes(content)
    return path


def test_values_are_taken_literally(tmp_path: Path) -> None:
    # given values a shell would expand or unquote
    path = _write(tmp_path, b'A=$HOME/x\nB="quoted"\nC=a=b\n')
    # when
    values = read_env_file(path)
    # then every character survives as written
    assert values == {"A": "$HOME/x", "B": '"quoted"', "C": "a=b"}


def test_carriage_returns_and_bom_are_dropped(tmp_path: Path) -> None:
    # given a file saved with a BOM and Windows line endings
    path = _write(tmp_path, b"\xef\xbb\xbfA=one\r\nB=two\r\n")
    # when
    values = read_env_file(path)
    # then neither the BOM nor the CR reaches a key or value
    assert values == {"A": "one", "B": "two"}


def test_comments_blanks_and_padding_are_ignored(tmp_path: Path) -> None:
    # given
    path = _write(tmp_path, b"# comment\n\n   \n  A  =  one  \n  # indented\n")
    # when
    values = read_env_file(path)
    # then
    assert values == {"A": "one"}


def test_an_empty_assignment_is_an_empty_value(tmp_path: Path) -> None:
    # given the shape of .env.sandbox.example
    path = _write(tmp_path, b"A=\n")
    # when / then
    assert read_env_file(path) == {"A": ""}


def test_a_repeated_key_keeps_the_later_value(tmp_path: Path) -> None:
    # given
    path = _write(tmp_path, b"A=one\nA=two\n")
    # when / then
    assert read_env_file(path) == {"A": "two"}

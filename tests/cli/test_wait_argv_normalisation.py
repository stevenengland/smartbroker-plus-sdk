"""Unit tests for the ``--wait`` argv rewrite.

Typer cannot express an option whose value is optional, so a bare
``--wait`` is rewritten to ``--wait=<default>`` before Typer parses. The
rewrite is a pure function over a token list and only applies to tokens
that follow the ``auth 2fa create`` subcommand path.
"""

from __future__ import annotations

import pytest

from smartbroker_plus_sdk._cli._wait_argv import (
    DEFAULT_WAIT_TIMEOUT,
    normalise_bare_wait,
)

_CREATE_PATH = ["auth", "2fa", "create"]
_DEFAULTED = f"--wait={DEFAULT_WAIT_TIMEOUT}"


class TestBareWaitOnTheCreatePath:
    def test_trailing_bare_wait_takes_the_default_timeout(self) -> None:
        assert normalise_bare_wait([*_CREATE_PATH, "--wait"]) == [
            *_CREATE_PATH,
            _DEFAULTED,
        ]

    def test_bare_wait_followed_by_another_flag_takes_the_default(self) -> None:
        argv = [*_CREATE_PATH, "--wait", "--non-interactive"]

        assert normalise_bare_wait(argv) == [
            *_CREATE_PATH,
            _DEFAULTED,
            "--non-interactive",
        ]

    def test_bare_wait_after_global_options_is_still_found(self) -> None:
        argv = ["--cache-dir", "/tmp/cache", *_CREATE_PATH, "--wait"]

        assert normalise_bare_wait(argv) == [
            "--cache-dir",
            "/tmp/cache",
            *_CREATE_PATH,
            _DEFAULTED,
        ]

    @pytest.mark.parametrize(
        "tail",
        [
            pytest.param(["--wait", "120"], id="space-separated"),
            pytest.param(["--wait=120"], id="equals-separated"),
        ],
    )
    def test_an_explicit_value_is_left_alone(self, tail: list[str]) -> None:
        assert normalise_bare_wait([*_CREATE_PATH, *tail]) == [*_CREATE_PATH, *tail]

    def test_a_negative_value_is_treated_as_a_value_not_a_flag(self) -> None:
        argv = [*_CREATE_PATH, "--wait=-1"]

        assert normalise_bare_wait(argv) == argv


class TestTokensOffTheCreatePath:
    def test_wait_without_the_subcommand_path_is_untouched(self) -> None:
        argv = ["orders", "list", "--wait"]

        assert normalise_bare_wait(argv) == argv

    def test_wait_before_the_subcommand_path_is_untouched(self) -> None:
        argv = ["--wait", *_CREATE_PATH]

        assert normalise_bare_wait(argv) == argv

    def test_a_partial_subcommand_path_does_not_arm_the_rewrite(self) -> None:
        argv = ["auth", "2fa", "refresh", "--wait"]

        assert normalise_bare_wait(argv) == argv

    def test_a_non_contiguous_subcommand_path_does_not_arm_the_rewrite(self) -> None:
        argv = ["auth", "2fa", "--cache-dir", "/tmp/cache", "create", "--wait"]

        assert normalise_bare_wait(argv) == argv

    def test_empty_argv_is_returned_unchanged(self) -> None:
        assert normalise_bare_wait([]) == []


def test_the_input_token_list_is_not_mutated() -> None:
    argv = [*_CREATE_PATH, "--wait"]

    normalise_bare_wait(argv)

    assert argv == [*_CREATE_PATH, "--wait"]

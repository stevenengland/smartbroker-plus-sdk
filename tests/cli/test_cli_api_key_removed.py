"""The ``--api-key`` option is gone, and its environment variable with it.

Typer rejects ``--api-key`` as it rejects any unknown spelling. A leftover
``SMARTBROKER_API_KEY`` in the operator's shell binds to nothing, so it is
ignored without a word.
"""

from tests.cli._harness import (
    Sbplus,
)

_USAGE_ERROR = 2
_OFFLINE_CMD = ("auth", "status")


def test_api_key_option_is_a_usage_error(sbplus: Sbplus) -> None:
    result = sbplus("--api-key", "legacy-key", *_OFFLINE_CMD)

    assert result.exit_code == _USAGE_ERROR
    assert "--api-key" in result.output


def test_leftover_api_key_env_var_is_ignored_silently(sbplus: Sbplus) -> None:
    baseline = sbplus(*_OFFLINE_CMD)

    result = sbplus(*_OFFLINE_CMD, env={"SMARTBROKER_API_KEY": "legacy-key"})

    assert result.exit_code == baseline.exit_code == 0
    assert result.stderr == baseline.stderr
    assert result.stdout == baseline.stdout

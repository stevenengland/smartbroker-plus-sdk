"""The CLI must only ever tell a user to run the executable we ship."""

import pathlib
from typing import Any

from smartbroker_plus_sdk._cli._app import app

_CLI_DIR = pathlib.Path("src/smartbroker_plus_sdk/_cli")
_ENCODING = "utf-8"
_WRONG = "smartbroker auth login"
_RIGHT = "sbplus auth login"


class TestRecoveryMessages:
    """Every recovery message names the installed console script."""

    def test_no_cli_message_names_a_nonexistent_executable(self) -> None:
        # given
        sources = sorted(_CLI_DIR.rglob("*.py"))
        assert sources, "no CLI sources found — check the working directory"

        # when
        offenders = [
            f"{path}:{number}"
            for path in sources
            for number, line in enumerate(
                path.read_text(encoding=_ENCODING).splitlines(), 1
            )
            if _WRONG in line
        ]

        # then
        assert offenders == [], (
            f"these lines name a 'smartbroker' executable that is not installed; "
            f"the console script is 'sbplus': {offenders}"
        )

    def test_status_tells_a_logged_out_user_to_run_sbplus(
        self, runner: Any, tmp_path: pathlib.Path
    ) -> None:
        # given an empty cache directory — no active credential
        # when
        result = runner.invoke(app, ["--cache-dir", str(tmp_path), "auth", "status"])

        # then
        assert result.exit_code == 0
        assert _RIGHT in result.output
        assert _WRONG not in result.output

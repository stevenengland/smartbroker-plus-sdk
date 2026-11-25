"""The ``sbplus`` skill's 2FA recipes keep the token id out of a transcript.

``sbplus auth 2fa`` prints text whatever ``-o`` says, and the text carries
the token id, a credential for as long as it is approved. The skill's
filter masks it only as a whole UUID, so these tests hold the documented
recipe to two things the filter cannot do for itself: every 2FA command is
piped through it, and the console is wide enough that the renderer never
splits the id before the filter sees it.
"""

import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest
from mockito import mock, when
from rich.console import Console

import smartbroker_plus_sdk._cli._auth_two_factor_cmd as two_fa_cmd_mod
from smartbroker_plus_sdk import ActiveCredential
from smartbroker_plus_sdk import ActiveCredentialStore
from smartbroker_plus_sdk import CachedToken
from smartbroker_plus_sdk import FileTokenCache
from smartbroker_plus_sdk import SmartbrokerClient
from smartbroker_plus_sdk import Token, TokenStatus
from smartbroker_plus_sdk._auth._token_cache._cached_token import CachedTwoFactorToken
from smartbroker_plus_sdk._cli._app import app
from tests.cli import _doc_sources  # private-import-allow: test-suite-internal helper

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SKILL_DIR = Path("skills")
_FILTER = _REPO_ROOT / _SKILL_DIR / "sbplus" / "redact.py"
_ENCODING = "utf-8"

_RECIPE = re.compile(
    r"COLUMNS=(?P<width>\d+) sbplus auth 2fa \S.* 2>\S+"
    r' \| python3 "\$SKILL/redact\.py"; echo "exit \$\{PIPESTATUS\[0\]\}"',
)
_TWO_FACTOR = "sbplus auth 2fa"

_BASE_URL = "http://api.example.com"
_CLIENT_ID = "test-client"
_TOKEN_ID = "3f2a9c1e-5b7d-4e0a-9c3b-1d2e3f4a5b6c"
_IAT = 1_767_225_600
_EXP = 1_767_229_200


def _skill_two_factor_commands() -> list[_doc_sources.Invocation]:
    return [
        written
        for written in _doc_sources.written_commands()
        if written.path.is_relative_to(_SKILL_DIR) and _TWO_FACTOR in written.command
    ]


def _recipe_width() -> str:
    widths = {
        found["width"]
        for written in _skill_two_factor_commands()
        if (found := _RECIPE.fullmatch(written.command))
    }
    assert len(widths) == 1, f"the 2FA recipes disagree on the width: {widths}"
    return widths.pop()


def _seed_cache(cache_dir: Path, two_factor: CachedTwoFactorToken | None) -> None:
    bearer = CachedToken(
        access_token="bearer",
        refresh_token="refresh",
        expires_at=time.time() + 3600,
        two_factor=two_factor,
    )
    FileTokenCache(cache_dir).save(f"{_BASE_URL}|{_CLIENT_ID}", bearer)
    ActiveCredentialStore(cache_dir).save(
        ActiveCredential(base_url=_BASE_URL, client_id=_CLIENT_ID),
    )


def _stub_client() -> None:
    two_factor = mock()
    when(two_factor).create_token("bearer").thenReturn(
        Token(id=_TOKEN_ID, status=TokenStatus.PENDING, iat=_IAT, exp=_EXP),
    )
    transactions = mock()
    when(transactions).list_pending().thenReturn([])
    client: Any = mock(SmartbrokerClient)
    client.two_factor = two_factor
    client.transactions = transactions
    when(client).get_valid_access_token().thenReturn("bearer")
    when(two_fa_cmd_mod).make_client(...).thenReturn(client)


def _filtered(text: str) -> str:
    return subprocess.run(
        [sys.executable, str(_FILTER)],
        input=text,
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
        encoding=_ENCODING,
        errors="replace",
    ).stdout


class TestTheSkillDocumentsOnlyTheFilteredRecipe:
    def test_every_2fa_command_in_the_skill_is_the_filtered_recipe(self) -> None:
        written = _skill_two_factor_commands()

        assert written, "no sbplus auth 2fa command harvested from skills/"
        bare = [
            f"{found.path}:{found.line}: {found.command}"
            for found in written
            if not _RECIPE.fullmatch(found.command)
        ]
        assert not bare, "2FA commands not run as the filtered recipe:\n" + (
            "\n".join(bare)
        )


class TestTheRecipeWidthKeepsTheTokenWhole:
    """Render the real command at the recipe's width, then filter it."""

    @pytest.mark.parametrize(
        ("command", "cached"),
        [
            (["create"], None),
            (
                ["status"],
                CachedTwoFactorToken(
                    id=_TOKEN_ID, status="APPROVED", iat=_IAT, exp=_EXP
                ),
            ),
        ],
    )
    def test_no_fragment_of_the_token_survives_the_filter(
        self,
        command: list[str],
        cached: CachedTwoFactorToken | None,
        runner: Any,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("COLUMNS", _recipe_width())
        # The module builds its Console at import, so the width must be swapped in.
        console = Console()
        monkeypatch.setattr(  # mockito-allow: module attr
            two_fa_cmd_mod, "_console", console
        )
        _seed_cache(tmp_path, cached)
        _stub_client()

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "2fa", *command],
        )

        assert result.exit_code == 0, result.output
        filtered = _filtered(result.output)
        assert "<UUID>" in filtered
        leaked = [part for part in _TOKEN_ID.split("-") if part in filtered]
        assert not leaked, f"token fragments survived the filter: {leaked}"

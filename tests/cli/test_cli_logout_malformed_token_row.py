"""``auth logout`` removes a token row it cannot parse, with nothing to revoke."""

import json
import re

import pytest

from tests._fake_broker import (
    FakeBroker,
)
from tests._seeding import (
    SeededCredential,
    Seeder,
)
from tests.cli._cache_race import (
    after_first_row_read,
    before_row_read,
)
from tests.cli._harness import (
    CliResult,
    Sbplus,
)

_TOKENS_FILENAME = "tokens.json"
_SAND_URL = "https://api.sand.paas.winning.wocio.de"
_URL_USER = "made-up-user"
_URL_PASSWORD = "made-up-password"  # pragma: allowlist secret
_SUPPLIED_SECRET = "supplied-secret"  # pragma: allowlist secret
_REMOVED_UNREADABLE = "removed the unreadable cached login for"


def _note_for(alias: str) -> str:
    return (
        f"Warning: {_REMOVED_UNREADABLE} {alias} (test-client @ {_SAND_URL}); "
        "its server session could not be ended."
    )


def _break_token_row(seed: Seeder, credential: SeededCredential) -> None:
    path = seed.cache_dir / _TOKENS_FILENAME
    rows = json.loads(path.read_text(encoding="utf-8"))
    rows[credential.key] = {"not": "a token"}
    path.write_text(json.dumps(rows), encoding="utf-8")


def _raw_token_keys(seed: Seeder) -> list[str]:
    path = seed.cache_dir / _TOKENS_FILENAME
    return list(json.loads(path.read_text(encoding="utf-8")))


def _with_userinfo(url: str) -> str:
    return url.replace("://", f"://{_URL_USER}:{_URL_PASSWORD}@", 1)


def _notes(result: CliResult) -> list[str]:
    pattern = f"Warning: {_REMOVED_UNREADABLE} .*?could not be ended\\."
    return re.findall(pattern, result.flat_stderr)


def _assert_only_the_note_for(result: CliResult, alias: str) -> None:
    notes = _notes(result)
    assert notes == [_note_for(alias)], result.stderr
    assert _URL_USER not in notes[0]
    assert _URL_PASSWORD not in notes[0]


@pytest.mark.parametrize(
    "argv", [(), ("fork",), ("--all",)], ids=["active", "alias", "all"]
)
def test_an_unparsable_row_is_removed_without_a_request(
    sbplus: Sbplus,
    seed: Seeder,
    broker: FakeBroker,
    argv: tuple[str, ...],
) -> None:
    fork = seed.credential("sand", base_url=_with_userinfo(_SAND_URL), alias="fork")
    _break_token_row(seed, fork)

    result = sbplus("auth", "logout", *argv)

    assert result.exit_code == 0, result.output
    assert broker.requests == []
    assert _raw_token_keys(seed) == []
    assert seed.active() is None
    _assert_only_the_note_for(result, "fork")


@pytest.mark.parametrize(
    "argv", [(), ("sand",), ("--all",)], ids=["active", "alias", "all"]
)
def test_a_supplied_secret_is_ignored_for_an_unparsable_row(
    sbplus: Sbplus,
    seed: Seeder,
    broker: FakeBroker,
    argv: tuple[str, ...],
) -> None:
    sand = seed.credential("sand")
    _break_token_row(seed, sand)

    result = sbplus(
        "auth",
        "logout",
        *argv,
        env={"SMARTBROKER_CLIENT_SECRET": _SUPPLIED_SECRET},
    )

    assert result.exit_code == 0, result.output
    assert broker.requests == []
    assert _raw_token_keys(seed) == []
    _assert_only_the_note_for(result, "sand")


def test_all_revokes_the_parsable_rows_and_removes_every_row(
    sbplus: Sbplus,
    seed: Seeder,
    broker: FakeBroker,
) -> None:
    sand = seed.credential("sand")
    seed.credential("prod", active=False)
    _break_token_row(seed, sand)

    result = sbplus("auth", "logout", "--all")

    assert result.exit_code == 0, result.output
    assert [request.url.host for request in broker.requests] == [
        "secure.smartbrokerplus.de"
    ]
    assert _raw_token_keys(seed) == []
    _assert_only_the_note_for(result, "sand")


@pytest.mark.parametrize("argv", [(), ("sand",)], ids=["active", "alias"])
def test_a_single_logout_keeps_another_credentials_unparsable_row(
    sbplus: Sbplus,
    seed: Seeder,
    broker: FakeBroker,
    argv: tuple[str, ...],
) -> None:
    seed.credential("sand")
    prod = seed.credential("prod", active=False)
    _break_token_row(seed, prod)

    result = sbplus("auth", "logout", *argv)

    assert result.exit_code == 0, result.output
    assert [request.url.host for request in broker.requests] == [
        "auth.sand.paas.winning.wocio.de"
    ]
    assert _raw_token_keys(seed) == [prod.key]
    assert _notes(result) == []


@pytest.mark.parametrize("argv", [(), ("--all",)], ids=["active", "all"])
def test_a_row_another_process_removes_as_logout_reads_it_is_not_unreadable(
    sbplus: Sbplus,
    seed: Seeder,
    broker: FakeBroker,
    argv: tuple[str, ...],
) -> None:
    sand = seed.credential("sand")
    before_row_read(seed.cache_dir, lambda cache: cache.delete(sand.key), sand.key)

    result = sbplus("auth", "logout", *argv)

    assert result.exit_code == 0, result.output
    assert _notes(result) == [], result.stderr
    assert broker.requests == []
    assert seed.active() is None


def test_an_unparsable_row_a_login_replaced_meanwhile_is_kept(
    sbplus: Sbplus, seed: Seeder, broker: FakeBroker
) -> None:
    # Given an unparsable row that a login replaces right after the read
    fork = seed.credential("sand", alias="fork")
    _break_token_row(seed, fork)
    after_first_row_read(
        seed.cache_dir,
        lambda _: _relogin(seed),
        fork.key,
    )

    # When it is logged out
    result = sbplus("auth", "logout", "fork")

    # Then the valid row is kept, and not reported as an unreadable removal
    assert result.exit_code == 0, result.output
    assert seed.token(fork) is not None
    assert _notes(result) == []
    assert "its tokens were kept" in result.flat_stderr


def _relogin(seed: Seeder) -> None:
    seed.credential("sand", alias="fork")

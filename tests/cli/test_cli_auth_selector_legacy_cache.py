"""A refused selector leaves a cache written by an older ``sbplus`` untouched.

Migrating such a cache renames the legacy preference and active-pointer
files, writes back the alias each aliasless row is given and announces it
with the row's cache key. A command refusing a selector, an auth command or
a data command, decides that before any of it, so the refusal changes no
file and prints no URL credentials; one that goes on migrates the cache and
announces each key without its URL credentials.
"""

import pytest

from tests._fake_broker import (
    FakeBroker,
)
from tests._seeding import (
    PREFS_FILENAME,
    SeededCredential,
    Seeder,
)
from tests.cli._harness import (
    Sbplus,
)
from tests.cli._selector_conflict import (
    PROD_AUTH_BASE,
    SAND_AUTH_BASE,
    cache_files,
    selector_conflict,
)

_CLIENT_ID = "test-client"
_SAND_CLIENT_ID = "sand-client"
_HOST = "api.fork.example.test"
_URL_USER = "made-up-user"
_URL_PASSWORD = "made-up-password"  # pragma: allowlist secret
_BASE_URL = f"https://{_URL_USER}:{_URL_PASSWORD}@{_HOST}"
_ACTIVE_FILENAME = "active_credential.json"
_LEGACY_PREFS_FILENAME = "account_prefs.json"
_LEGACY_ACTIVE_FILENAME = "active_account.json"

_REFUSED = selector_conflict(
    f"{_HOST} ({_CLIENT_ID} @ https://{_HOST})", PROD_AUTH_BASE, SAND_AUTH_BASE
)


def _aliasless_prod_row(seed: Seeder) -> SeededCredential:
    """An active credential at production whose preferences row has no alias."""
    cred = seed.without_prefs(_BASE_URL, client_id=_CLIENT_ID, active=True)
    seed.prefs_row(cred.key, "prod", None, None)
    return cred


def _rename_to_legacy_filenames(seed: Seeder) -> None:
    cache_dir = seed.cache_dir
    (cache_dir / PREFS_FILENAME).rename(cache_dir / _LEGACY_PREFS_FILENAME)
    (cache_dir / _ACTIVE_FILENAME).rename(cache_dir / _LEGACY_ACTIVE_FILENAME)


@pytest.mark.parametrize("legacy_filenames", [False, True], ids=["rows", "files"])
@pytest.mark.parametrize(
    "argv",
    [
        ("auth", "logout"),
        ("auth", "logout", _HOST),
        ("auth", "logout", "--all"),
        ("auth", "status"),
        ("auth", "status", _HOST),
        ("auth", "refresh"),
        ("auth", "refresh", _HOST),
        ("portfolios", "list"),
    ],
    ids=[
        "logout",
        "logout-alias",
        "logout-all",
        "status",
        "status-alias",
        "refresh",
        "refresh-alias",
        "data-command",
    ],
)
def test_a_refusal_migrates_nothing_and_shows_no_url_credentials(
    sbplus: Sbplus,
    seed: Seeder,
    broker: FakeBroker,
    argv: tuple[str, ...],
    legacy_filenames: bool,
) -> None:
    _aliasless_prod_row(seed)
    if legacy_filenames:
        _rename_to_legacy_filenames(seed)
    before = cache_files(seed)

    result = sbplus("--env", "sand", *argv)

    assert result.exit_code == 2, result.output
    assert _REFUSED in result.flat_stderr
    assert broker.requests == []
    assert cache_files(seed) == before
    assert _URL_USER not in result.output
    assert _URL_PASSWORD not in result.output


@pytest.mark.parametrize(
    "argv",
    [("auth", "status"), ("auth", "status", _HOST)],
    ids=["active", "alias"],
)
def test_an_accepted_selector_still_migrates_the_cache(
    sbplus: Sbplus,
    seed: Seeder,
    argv: tuple[str, ...],
) -> None:
    cred = _aliasless_prod_row(seed)
    _rename_to_legacy_filenames(seed)

    result = sbplus("--env", "prod", *argv)

    assert result.exit_code == 0, result.output
    assert f"{_HOST} ({_CLIENT_ID} @ {_BASE_URL})" in result.stdout
    files = cache_files(seed)
    assert _ACTIVE_FILENAME in files
    assert _LEGACY_ACTIVE_FILENAME not in files
    assert _LEGACY_PREFS_FILENAME not in files
    assert seed.stored_prefs()[cred.key]["alias"] == _HOST
    assert f"migrated: https://{_HOST}|{_CLIENT_ID} → alias '{_HOST}'" in (
        result.stderr.splitlines()
    )
    assert _URL_USER not in result.stderr
    assert _URL_PASSWORD not in result.stderr


def _colliding_rows(seed: Seeder) -> None:
    """A sandbox row, then the production row, both aliasless at one host.

    Both derive the host as their alias; the second one gets it suffixed.
    """
    sand = seed.without_prefs(
        f"https://{_HOST}", client_id=_SAND_CLIENT_ID, active=False
    )
    seed.prefs_row(sand.key, "sand", None, None)
    _aliasless_prod_row(seed)


@pytest.mark.parametrize(
    "command", ["logout", "status", "refresh"], ids=["logout", "status", "refresh"]
)
def test_a_suffixed_derived_alias_is_refused_on_its_own_server(
    sbplus: Sbplus,
    seed: Seeder,
    broker: FakeBroker,
    command: str,
) -> None:
    _colliding_rows(seed)
    before = cache_files(seed)

    result = sbplus("--env", "sand", "auth", command, f"{_HOST}-2")

    assert result.exit_code == 2, result.output
    assert (
        selector_conflict(
            f"{_HOST}-2 ({_CLIENT_ID} @ https://{_HOST})",
            PROD_AUTH_BASE,
            SAND_AUTH_BASE,
        )
        in result.flat_stderr
    )
    assert broker.requests == []
    assert cache_files(seed) == before
    assert _URL_PASSWORD not in result.output


def test_the_unsuffixed_derived_alias_names_the_first_row(
    sbplus: Sbplus,
    seed: Seeder,
) -> None:
    _colliding_rows(seed)

    result = sbplus("--env", "sand", "auth", "status", _HOST)

    assert result.exit_code == 0, result.output
    assert f"{_HOST} ({_SAND_CLIENT_ID} @ https://{_HOST})" in result.stdout

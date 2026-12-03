"""Any refusal leaves a cache written by an older ``sbplus`` exactly as it was.

Migrating such a cache renames the legacy preference and active-pointer
files, writes back the alias each aliasless row is given and announces it.
A command that checks a selector migrates only once nothing is left to
refuse, so every refusal it can make, whichever comes first, changes no file,
prints no ``migrated:`` line and sends nothing.
"""

from __future__ import annotations

from typing import Callable

import pytest

from smartbroker_plus_sdk import FileTokenCache
from tests._fake_broker import (
    FakeBroker,
)
from tests._seeding import (
    PREFS_FILENAME,
    Seeder,
)
from tests._token_state import (
    EXPIRED,
)
from tests.cli._harness import (
    Sbplus,
)
from tests.cli._selector_conflict import (
    cache_files,
)

_BOUND_SECRET = "bound-secret"  # pragma: allowlist secret
_SUPPLIED_SECRET = "supplied-secret"  # pragma: allowlist secret
_FORK = "https://api.fork.example.test"
_FORK_AUTH = "https://auth.fork.example.test/realms/fork"
_ACTIVE_FILENAME = "active_credential.json"
_LEGACY_PREFS_FILENAME = "account_prefs.json"
_LEGACY_ACTIVE_FILENAME = "active_account.json"

_Seed = Callable[[Seeder], None]


def _conflicting_selector(seed: Seeder) -> None:
    seed.credential("prod", client_secret=_BOUND_SECRET)


def _bound_secret(seed: Seeder) -> None:
    seed.credential("sand", token=EXPIRED, client_secret=_BOUND_SECRET)


def _no_stored_server(seed: Seeder) -> None:
    seed.without_prefs(
        "http://api.example.com", token=EXPIRED, client_secret=_BOUND_SECRET
    )


def _no_bound_issuer(seed: Seeder) -> None:
    seed.credential("sand", token=EXPIRED, client_secret=_BOUND_SECRET, legacy=True)


def _bound_elsewhere(seed: Seeder) -> None:
    prod = seed.credential("prod", client_secret=_BOUND_SECRET)
    seed.prefs_row(prod.key, "sand", None, "prod")


def _no_token(seed: Seeder) -> None:
    sand = seed.credential("sand", client_secret=_BOUND_SECRET)
    FileTokenCache(seed.cache_dir).delete(sand.key)


def _none_active(seed: Seeder) -> None:
    seed.credential("sand", client_secret=_BOUND_SECRET, active=False)


def _legacy(seed: Seeder, target: _Seed) -> None:
    """Seed ``target``, an aliasless row beside it, under the legacy file names."""
    bystander = seed.without_prefs(_FORK, client_id="bystander", active=False)
    seed.prefs_row(bystander.key, None, _FORK_AUTH, None)
    target(seed)
    cache_dir = seed.cache_dir
    (cache_dir / PREFS_FILENAME).rename(cache_dir / _LEGACY_PREFS_FILENAME)
    active = cache_dir / _ACTIVE_FILENAME
    if active.exists():
        active.rename(cache_dir / _LEGACY_ACTIVE_FILENAME)


_SELECTOR = ("--env", "sand")
_SECRET = ("--client-secret", _SUPPLIED_SECRET)
_DATA = ("portfolios", "list")


def _case(case_id: str, target: _Seed, argv: tuple[str, ...], exit_code: int) -> object:
    return pytest.param(target, argv, exit_code, id=case_id)


_REFUSALS = [
    _case("selector-logout", _conflicting_selector, (*_SELECTOR, "auth", "logout"), 2),
    _case(
        "selector-refresh", _conflicting_selector, (*_SELECTOR, "auth", "refresh"), 2
    ),
    _case("selector-status", _conflicting_selector, (*_SELECTOR, "auth", "status"), 2),
    _case("selector-data-command", _conflicting_selector, (*_SELECTOR, *_DATA), 2),
    _case("secret-logout", _bound_secret, (*_SECRET, "auth", "logout"), 2),
    _case("secret-refresh", _bound_secret, (*_SECRET, "auth", "refresh"), 2),
    _case("secret-data-command", _bound_secret, (*_SECRET, *_DATA), 2),
    _case("no-server-refresh", _no_stored_server, ("auth", "refresh"), 2),
    _case("no-server-data-command", _no_stored_server, _DATA, 2),
    _case("no-bound-issuer-refresh", _no_bound_issuer, ("auth", "refresh"), 2),
    _case("no-bound-issuer-data-command", _no_bound_issuer, _DATA, 2),
    _case(
        "bound-elsewhere-logout", _bound_elsewhere, (*_SELECTOR, "auth", "logout"), 2
    ),
    _case(
        "bound-elsewhere-refresh",
        _bound_elsewhere,
        (*_SELECTOR, "auth", "refresh"),
        2,
    ),
    _case("bound-elsewhere-data-command", _bound_elsewhere, (*_SELECTOR, *_DATA), 2),
    _case("no-token-refresh", _no_token, ("auth", "refresh"), 1),
    _case("no-token-data-command", _no_token, _DATA, 2),
    _case("unknown-alias-logout", _bound_secret, ("auth", "logout", "nosuch"), 1),
    _case("unknown-alias-refresh", _bound_secret, ("auth", "refresh", "nosuch"), 1),
    _case("unknown-alias-status", _bound_secret, ("auth", "status", "nosuch"), 1),
    _case("raw-key-logout", _bound_secret, ("auth", "logout", "a|b"), 1),
    _case("raw-key-refresh", _bound_secret, ("auth", "refresh", "a|b"), 1),
    _case("raw-key-status", _bound_secret, ("auth", "status", "a|b"), 1),
    _case("raw-key-use", _bound_secret, ("auth", "use", "a|b"), 1),
    _case("none-active-logout", _none_active, ("auth", "logout"), 1),
    _case("none-active-refresh", _none_active, ("auth", "refresh"), 1),
    _case("none-active-data-command", _none_active, _DATA, 2),
]


@pytest.mark.parametrize(("target", "argv", "exit_code"), _REFUSALS)
def test_a_refusal_leaves_a_legacy_cache_as_it_was(
    sbplus: Sbplus,
    seed: Seeder,
    broker: FakeBroker,
    target: _Seed,
    argv: tuple[str, ...],
    exit_code: int,
) -> None:
    _legacy(seed, target)
    before = cache_files(seed)

    result = sbplus(*argv)

    assert result.exit_code == exit_code, result.output
    assert cache_files(seed) == before
    assert "migrated:" not in result.stderr
    assert broker.requests == []

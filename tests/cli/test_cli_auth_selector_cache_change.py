"""A command checks a selector against the credentials it acts on, and acts on those.

``auth logout``, ``auth refresh`` and ``auth status`` resolve their targets
once, from the cache as they find it when they start reading it, read each
target's token row, check the selector against those targets and then act on
exactly them. Another ``sbplus`` may change the cache meanwhile, for example
``auth use prod`` or a login that adds a row. A change the command finds when
it opens the cache is refused like any other conflict; one made after it read
its targets' rows changes neither what it checked nor what it acts on.
"""

import pytest

from tests._fake_broker import (
    FakeBroker,
)
from tests._seeding import (
    CLIENT_ID,
    SeededCredential,
    Seeder,
)
from tests.cli._cache_race import (
    after_first_row_read,
    before_first_listing,
)
from tests.cli._harness import (
    Sbplus,
)
from tests.cli._selector_conflict import (
    PROD_AUTH_BASE,
    SAND_AUTH_BASE,
    selector_conflict,
)

_PROD_URL = "https://api.smartbrokerplus.de"
_PROD_REFUSED = selector_conflict(
    f"prod ({CLIENT_ID} @ {_PROD_URL})", PROD_AUTH_BASE, SAND_AUTH_BASE
)


_ONE_TARGET = pytest.mark.parametrize(
    "argv",
    [("auth", "logout"), ("auth", "status"), ("auth", "refresh")],
    ids=["logout", "status", "refresh"],
)
_SAND_HOST = "auth.sand.paas.winning.wocio.de"


@_ONE_TARGET
def test_a_credential_activated_meanwhile_is_refused(
    sbplus: Sbplus,
    seed: Seeder,
    broker: FakeBroker,
    argv: tuple[str, ...],
) -> None:
    seed.credential("sand")
    prod = seed.credential("prod", active=False)
    before_first_listing(seed.cache_dir, lambda _cache: seed.activate(prod))

    result = sbplus("--env", "sand", *argv)

    assert result.exit_code == 2, result.output
    assert _PROD_REFUSED in result.flat_stderr
    assert broker.requests == []
    assert seed.token(prod) is not None
    assert "prod (" not in result.stdout


def test_logout_all_refuses_a_credential_added_meanwhile(
    sbplus: Sbplus,
    seed: Seeder,
    broker: FakeBroker,
) -> None:
    sand = seed.credential("sand")
    added: list[object] = []
    before_first_listing(
        seed.cache_dir,
        lambda _cache: added.append(seed.credential("prod", active=False)),
    )

    result = sbplus("--env", "sand", "auth", "logout", "--all")

    assert result.exit_code == 2, result.output
    assert _PROD_REFUSED in result.flat_stderr
    assert broker.requests == []
    assert len(added) == 1
    assert sorted(seed.cached_keys()) == sorted([sand.key, f"{_PROD_URL}|{CLIENT_ID}"])


@_ONE_TARGET
def test_a_credential_activated_after_the_read_is_not_acted_on(
    sbplus: Sbplus,
    seed: Seeder,
    broker: FakeBroker,
    argv: tuple[str, ...],
) -> None:
    seed.credential("sand")
    prod = seed.credential("prod", active=False)
    after_first_row_read(seed.cache_dir, lambda _cache: seed.activate(prod))

    result = sbplus("--env", "sand", *argv)

    assert result.exit_code == 0, result.output
    assert "was issued by" not in result.output
    assert {request.url.host for request in broker.requests} <= {_SAND_HOST}
    assert seed.token(prod) is not None
    assert _active_key(seed) == prod.key
    assert f"sand ({CLIENT_ID} @ " in result.output


def test_logout_all_leaves_a_credential_added_after_the_read(
    sbplus: Sbplus,
    seed: Seeder,
    broker: FakeBroker,
) -> None:
    seed.credential("sand")
    added: list[SeededCredential] = []
    after_first_row_read(
        seed.cache_dir,
        lambda _cache: added.append(seed.credential("prod", active=False)),
    )

    result = sbplus("--env", "sand", "auth", "logout", "--all")

    assert result.exit_code == 0, result.output
    assert [request.url.host for request in broker.requests] == [_SAND_HOST]
    assert [prod.key for prod in added] == seed.cached_keys()
    assert list(seed.stored_prefs()) == seed.cached_keys()


def _active_key(seed: Seeder) -> str | None:
    active = seed.active()
    return None if active is None else f"{active.base_url}|{active.client_id}"

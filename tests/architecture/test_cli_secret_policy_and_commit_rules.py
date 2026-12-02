"""What the secret policy, the preparation steps and the token commit decide.

The seam guard beside this file keeps these values in their own modules; the
tests here pin what their producers decide: which secret a policy chooses,
which policy a call site refuses at run time, which row a target is checked
with, and whether a commit binds the secret it writes.
"""

import pathlib
from typing import Any, Optional

import pytest
from mockito import when

from smartbroker_plus_sdk import FileTokenCache
from smartbroker_plus_sdk._cli import (  # private-import-allow: pins the internal producers' decisions
    _prompts as prompts_mod,
)
from smartbroker_plus_sdk._cli._checked_target import (  # private-import-allow: pins the internal producers' decisions
    check_targets,
)
from smartbroker_plus_sdk._cli._context import (  # private-import-allow: pins the internal producers' decisions
    CliContext,
)
from smartbroker_plus_sdk._cli._credential import (  # private-import-allow: pins the internal producers' decisions
    Credential,
)
from smartbroker_plus_sdk._cli._credential_cache import (  # private-import-allow: pins the internal producers' decisions
    CredentialCache,
)
from smartbroker_plus_sdk._cli._credential_read import (  # private-import-allow: pins the internal producers' decisions
    read_credential,
)
from smartbroker_plus_sdk._cli._login_destination import (  # private-import-allow: pins the internal producers' decisions
    fallback_destination,
    new_credential_destination,
)
from smartbroker_plus_sdk._cli._prepared_credential import (  # private-import-allow: pins the internal producers' decisions
    prepare_credential,
)
from smartbroker_plus_sdk._cli._secret_policy import (  # private-import-allow: pins the internal producers' decisions
    SecretPolicy,
    choose_secret,
)
from smartbroker_plus_sdk._cli._token_commit import (  # private-import-allow: pins the internal producers' decisions
    login_commit,
    refresh_commit,
)
from tests.architecture._cli_credential_values import (
    SECRET,
    SUPPLIED,
    cached_read,
    checked,
    entry,
    prepared,
    snapshot,
)

_TYPED = "typed-secret"  # pragma: allowlist secret


def test_the_prepared_value_binds_the_target_its_token_and_the_chosen_secret(
    tmp_path: pathlib.Path,
) -> None:
    value = prepared(tmp_path)

    assert value.target.entry == entry("sand")
    assert value.token.refresh_token == "refresh"
    assert value.secret == SECRET


def test_a_credential_is_read_with_its_own_row_only(tmp_path: pathlib.Path) -> None:
    snapshot(tmp_path, entry("prod"))

    read = read_credential(FileTokenCache(tmp_path), entry("sand"))

    assert read.snapshot.cache_key == entry("sand").cache_key
    assert not read.snapshot.has_row


def test_each_checked_target_of_a_list_carries_its_own_read(
    tmp_path: pathlib.Path,
) -> None:
    reads = [cached_read(tmp_path, entry("prod")), cached_read(tmp_path, entry("sand"))]

    targets = check_targets(CliContext(), reads)

    assert [target.snapshot for target in targets] == [read.snapshot for read in reads]


def test_a_checked_target_carries_the_row_it_was_checked_with(
    tmp_path: pathlib.Path,
) -> None:
    read = cached_read(tmp_path, entry("sand"))

    assert checked(tmp_path, read).snapshot is read.snapshot


def test_an_empty_row_prepares_no_credential(tmp_path: pathlib.Path) -> None:
    assert (
        prepare_credential(CliContext(), checked(tmp_path), SecretPolicy.REUSE_BOUND)
        is None
    )


_CACHED_POLICIES = [
    SecretPolicy.REUSE_BOUND,
    SecretPolicy.ROTATE,
    SecretPolicy.LOGIN_TARGETED,
    SecretPolicy.LOGIN_PICKED,
]
_NOT_FALLBACK_POLICIES = [
    SecretPolicy.REUSE_BOUND,
    SecretPolicy.ROTATE,
    SecretPolicy.LOGIN_NEW,
]


@pytest.mark.parametrize("policy", _CACHED_POLICIES, ids=lambda p: p.name)
def test_a_cached_policy_chooses_only_for_a_checked_target(
    policy: SecretPolicy,
) -> None:
    choose: Any = choose_secret

    with pytest.raises(ValueError):
        choose(CliContext(client_secret=SUPPLIED), policy, None)


def test_the_new_credential_policy_chooses_for_no_cached_target(
    tmp_path: pathlib.Path,
) -> None:
    choose: Any = choose_secret

    with pytest.raises(ValueError):
        choose(
            CliContext(client_secret=SUPPLIED),
            SecretPolicy.LOGIN_NEW,
            checked(tmp_path),
        )


@pytest.mark.parametrize("cached", [True, False], ids=["cached", "empty"])
def test_a_cached_credential_is_never_prepared_under_the_new_credential_policy(
    tmp_path: pathlib.Path, cached: bool
) -> None:
    sand = entry("sand")
    read = (
        cached_read(tmp_path, sand)
        if cached
        else read_credential(FileTokenCache(tmp_path), sand)
    )
    prepare: Any = prepare_credential

    with pytest.raises(ValueError):
        prepare(
            CliContext(client_secret=SUPPLIED),
            checked(tmp_path, read),
            SecretPolicy.LOGIN_NEW,
        )


@pytest.mark.parametrize("policy", _NOT_FALLBACK_POLICIES, ids=lambda p: p.name)
def test_a_login_fallback_takes_only_a_login_fallback_policy(
    tmp_path: pathlib.Path, policy: SecretPolicy
) -> None:
    fallback: Any = fallback_destination

    with pytest.raises(ValueError):
        fallback(
            CliContext(client_secret=SUPPLIED),
            checked(tmp_path, cached_read(tmp_path, entry("sand"))),
            policy,
        )


@pytest.mark.parametrize(
    ("policy", "secret"),
    [(SecretPolicy.LOGIN_TARGETED, SUPPLIED), (SecretPolicy.LOGIN_PICKED, SECRET)],
    ids=["targeted", "picked"],
)
def test_a_login_fallback_policy_still_chooses_its_secret(
    tmp_path: pathlib.Path, policy: Any, secret: str
) -> None:
    destination = fallback_destination(
        CliContext(client_secret=SUPPLIED),
        checked(tmp_path, cached_read(tmp_path, entry("sand"))),
        policy,
    )

    assert destination.secret == secret


@pytest.mark.parametrize(
    ("policy", "supplied", "cached", "binds"),
    [
        (SecretPolicy.REUSE_BOUND, "", SECRET, False),
        (SecretPolicy.REUSE_BOUND, SECRET, SECRET, False),
        (SecretPolicy.ROTATE, SUPPLIED, SECRET, True),
        (SecretPolicy.LOGIN_TARGETED, SUPPLIED, SECRET, True),
        (SecretPolicy.LOGIN_TARGETED, "", SECRET, False),
        (SecretPolicy.LOGIN_TARGETED, "", None, True),
        (SecretPolicy.LOGIN_PICKED, SUPPLIED, SECRET, False),
        (SecretPolicy.LOGIN_PICKED, SUPPLIED, None, True),
    ],
    ids=[
        "reuse",
        "reuse-repeated",
        "rotate",
        "targeted-supplied",
        "targeted-cached",
        "targeted-none-cached",
        "picked",
        "picked-none-cached",
    ],
)
def test_a_refresh_commit_binds_only_what_its_policy_took_from_the_operator(
    tmp_path: pathlib.Path,
    policy: Any,
    supplied: str,
    cached: Optional[str],
    binds: bool,
) -> None:
    value = prepare_credential(
        CliContext(client_secret=supplied),
        checked(tmp_path, cached_read(tmp_path, entry("sand"), cached)),
        policy,
    )
    assert value is not None

    commit = refresh_commit(value)

    assert commit.started_from is value.token
    assert commit.binds_secret is binds


@pytest.mark.parametrize(
    ("policy", "supplied", "cached", "secret", "binds"),
    [
        (SecretPolicy.LOGIN_TARGETED, SUPPLIED, SECRET, SUPPLIED, True),
        (SecretPolicy.LOGIN_TARGETED, "", None, _TYPED, True),
        (SecretPolicy.LOGIN_PICKED, SUPPLIED, SECRET, SECRET, False),
        (SecretPolicy.LOGIN_PICKED, SUPPLIED, None, _TYPED, True),
    ],
    ids=[
        "targeted-supplied",
        "targeted-typed",
        "picked-cached",
        "picked-typed",
    ],
)
def test_a_fallback_commit_starts_from_the_row_the_login_read(
    tmp_path: pathlib.Path,
    policy: Any,
    supplied: str,
    cached: Optional[str],
    secret: str,
    binds: bool,
) -> None:
    when(prompts_mod).prompt_if_missing(...).thenAnswer(
        lambda value, *_, **__: value or _TYPED
    )
    read = cached_read(tmp_path, entry("sand"), cached)
    destination = fallback_destination(
        CliContext(client_secret=supplied), checked(tmp_path, read), policy
    )

    commit = login_commit(destination)

    assert destination.secret == secret
    assert commit.started_from is read.snapshot.token
    assert commit.binds_secret is binds


@pytest.mark.parametrize("cached", [False, True], ids=["first-login", "existing-row"])
def test_a_new_credential_commit_creates_or_binds_the_supplied_secret(
    tmp_path: pathlib.Path, cached: bool
) -> None:
    sand = entry("sand")
    if cached:
        snapshot(tmp_path, sand)
    destination = new_credential_destination(
        CliContext(client_secret=SUPPLIED),
        Credential(base_url=sand.base_url, client_id=sand.client_id),
        checked(tmp_path).require_issuer(),
        CredentialCache(tmp_path).read(),
    )

    commit = login_commit(destination)

    assert (commit.started_from is None) is not cached
    assert commit.binds_secret is True

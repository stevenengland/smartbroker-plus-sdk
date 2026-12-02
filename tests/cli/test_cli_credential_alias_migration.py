"""Legacy preference rows gain an alias the first time a command reads them.

Covers acceptance criteria AC6, AC7, AC8 of slice #400, as an operator sees
them:

- AC6: a single legacy row (``alias=None``) is given an alias derived from
  its base URL, the change is persisted, and the next command neither
  rewrites the file nor announces anything.
- AC7: collision suffixing assigns ``prod``, ``prod-2``, ``prod-3`` to
  successive legacy rows that derive to the same alias.
- AC8: one ``migrated: <key> → alias '<alias>'`` line on stderr per newly
  derived alias, once per run.

A cache directory the migration cannot write to is simulated by failing the
stdlib ``tempfile.mkstemp`` every store write goes through: the devcontainer
runs as root, for whom a ``chmod``-ed read-only directory is still writable.
"""

from __future__ import annotations

import errno
import logging
import tempfile

import pytest
from mockito import when

from tests._fake_broker import (
    B2B,
    FakeBroker,
)
from tests._seeding import (
    CLIENT_ID,
    CLIENT_SECRET,
    PREFS_FILENAME,
    NamedEnv,
    SeededCredential,
    Seeder,
    api_base_of,
)
from tests._wire_shapes import (
    portfolio_json,
)
from tests.cli._cache_race import (
    after_first_row_read,
)
from tests.cli._harness import (
    CliResult,
    Sbplus,
)

# The documented parent logger: module paths below it are internal.
_SDK_LOGGER = "smartbroker_plus_sdk"
_SAND_URL = "https://api.sand.paas.winning.wocio.de"
_PERSIST_WARNING = "Could not persist migrated aliases"
_PROD_URL = "https://api.smartbrokerplus.de"


def _legacy(
    seed: Seeder, env: NamedEnv, client_id: str = CLIENT_ID
) -> SeededCredential:
    """A cached credential whose prefs row predates aliases."""
    cred = seed.without_prefs(api_base_of(env), client_id=client_id, active=False)
    seed.prefs_row(cred.key, env, None, None)
    return cred


def _notices(stderr: str) -> list[str]:
    return [line for line in stderr.splitlines() if line.startswith("migrated:")]


def _aliases(seed: Seeder) -> list[str]:
    return sorted(str(row["alias"]) for row in seed.stored_prefs().values())


def _persist_warnings(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [
        record
        for record in caplog.records
        if record.getMessage().startswith(_PERSIST_WARNING)
    ]


def _make_cache_unwritable() -> None:
    """Fail every later store write as on a read-only mount; call after seeding."""
    when(tempfile).mkstemp(...).thenRaise(OSError(errno.EROFS, "Read-only file system"))


def _list_without_writing(
    sbplus: Sbplus, seed: Seeder, caplog: pytest.LogCaptureFixture
) -> CliResult:
    """Run ``auth list`` where any store write would fail, and prove none was tried.

    A file timestamp alone is too coarse a witness on some filesystems: a
    rewrite within the same clock tick would leave it unchanged. Failing
    every write instead makes an attempted one surface as the persist
    warning, and the file's identity and bytes must survive too.
    """
    prefs_file = seed.cache_dir / PREFS_FILENAME
    before = prefs_file.stat()
    content = prefs_file.read_bytes()
    _make_cache_unwritable()

    with caplog.at_level(logging.WARNING, logger=_SDK_LOGGER):
        result = sbplus("auth", "list")

    after = prefs_file.stat()
    assert (after.st_ino, after.st_mtime_ns) == (before.st_ino, before.st_mtime_ns)
    assert prefs_file.read_bytes() == content
    assert caplog.records == []
    return result


class TestSingleLegacyRow:
    """AC6 — derive, persist, and leave the next command nothing to do."""

    def test_the_row_is_listed_under_its_derived_alias(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        _legacy(seed, "sand")

        result = sbplus("auth", "list")

        assert result.exit_code == 0, result.output
        assert result.stdout.splitlines() == ["  sand"]

    def test_the_derived_alias_is_persisted(self, sbplus: Sbplus, seed: Seeder) -> None:
        cred = _legacy(seed, "sand")

        sbplus("auth", "list")

        assert seed.stored_prefs()[cred.key]["alias"] == "sand"

    def test_the_next_command_neither_writes_nor_announces(
        self, sbplus: Sbplus, seed: Seeder, caplog: pytest.LogCaptureFixture
    ) -> None:
        _legacy(seed, "sand")
        sbplus("auth", "list")

        result = _list_without_writing(sbplus, seed, caplog)

        assert result.exit_code == 0, result.output
        assert _notices(result.stderr) == []

    def test_an_api_command_resolves_the_server_from_the_migrated_row(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        cred = _legacy(seed, "sand")
        seed.activate(cred)
        route = broker.on("GET", f"{B2B}/portfolios", json=[portfolio_json()])

        result = sbplus("-o", "json", "portfolios", "list")

        assert result.exit_code == 0, result.output
        assert route.hits == 1
        assert _notices(result.stderr) == [f"migrated: {cred.key} → alias 'sand'"]
        assert seed.stored_prefs()[cred.key]["alias"] == "sand"


class TestCollisionSuffixing:
    """AC7 — same derived alias across rows yields ``prod``, ``prod-2``, ``prod-3``."""

    def test_two_legacy_prod_rows_yield_prod_and_prod_2(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        _legacy(seed, "prod", "cid-a")
        _legacy(seed, "prod", "cid-b")

        sbplus("auth", "list")

        assert _aliases(seed) == ["prod", "prod-2"]

    def test_three_legacy_prod_rows_yield_prod_prod_2_prod_3(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        for client_id in ("cid-a", "cid-b", "cid-c"):
            _legacy(seed, "prod", client_id)

        sbplus("auth", "list")

        assert _aliases(seed) == ["prod", "prod-2", "prod-3"]

    def test_suffix_skips_an_already_aliased_row(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.credential("prod", client_id="cid-a", active=False)
        legacy = _legacy(seed, "prod", "cid-b")

        sbplus("auth", "list")

        assert seed.stored_prefs()[legacy.key]["alias"] == "prod-2"

    def test_suffix_fills_a_gap_between_taken_names(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.prefs_row(f"{_SAND_URL}|cid-a", "sand", None, "sand")
        seed.prefs_row(f"{_SAND_URL}|cid-c", "sand", None, "sand-3")
        legacy = _legacy(seed, "sand", "cid-b")

        sbplus("auth", "list")

        assert seed.stored_prefs()[legacy.key]["alias"] == "sand-2"

    def test_a_custom_server_row_derives_its_api_hostname(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        cred = seed.without_prefs("https://api.example.test")
        seed.prefs_row(cred.key, None, "https://sso.example.test/realms/x", None)

        sbplus("auth", "list")

        assert seed.stored_prefs()[cred.key]["alias"] == "api.example.test"


class TestStderrNotice:
    """AC8 — one stderr line per newly derived alias."""

    def test_emits_one_line_per_derived_alias(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        sand = _legacy(seed, "sand")
        prod = _legacy(seed, "prod", "cid-2")

        result = sbplus("auth", "list")

        assert sorted(_notices(result.stderr)) == sorted(
            [
                f"migrated: {sand.key} → alias 'sand'",
                f"migrated: {prod.key} → alias 'prod'",
            ]
        )

    def test_notice_is_the_only_stderr_line(self, sbplus: Sbplus, seed: Seeder) -> None:
        cred = _legacy(seed, "sand")

        result = sbplus("auth", "list")

        assert result.stderr.strip() == f"migrated: {cred.key} → alias 'sand'"

    def test_a_row_without_an_alias_field_is_migrated_too(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        cred = seed.without_prefs(api_base_of("sand"))
        (seed.cache_dir / PREFS_FILENAME).write_text(
            f'{{"{cred.key}": {{"schema_version": 1, "environment": "sand"}}}}',
            encoding="utf-8",
        )

        result = sbplus("auth", "list")

        assert _notices(result.stderr) == [f"migrated: {cred.key} → alias 'sand'"]


class TestAlreadyMigrated:
    """Already-aliased rows: no derivation, no writes, no stderr."""

    def test_no_writes_when_all_rows_have_aliases(
        self, sbplus: Sbplus, seed: Seeder, caplog: pytest.LogCaptureFixture
    ) -> None:
        seed.credential("sand")

        result = _list_without_writing(sbplus, seed, caplog)

        assert result.exit_code == 0, result.output
        assert _notices(result.stderr) == []

    def test_no_prefs_file_is_created_by_a_read(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.without_prefs(api_base_of("sand"))

        sbplus("auth", "list")

        assert not (seed.cache_dir / PREFS_FILENAME).exists()


class TestUnwritableCache:
    """A read stays a read when the migration write cannot land.

    The migration persists as a side effect of a load, so an unwritable
    cache directory — root-owned after a ``sudo`` invocation, a read-only
    mount, a full disk — would otherwise turn every read-only command
    (``auth list``, ``auth status``) into an error exit over a write it
    never asked for.
    """

    def test_a_read_only_command_still_shows_the_migrated_alias(
        self, sbplus: Sbplus, seed: Seeder, caplog: pytest.LogCaptureFixture
    ) -> None:
        cred = _legacy(seed, "sand")
        seed.activate(cred)
        _make_cache_unwritable()

        with caplog.at_level(logging.WARNING, logger=_SDK_LOGGER):
            listed = sbplus("auth", "list")
            status = sbplus("auth", "status")

        assert listed.exit_code == 0, listed.output
        assert listed.stdout.splitlines() == ["* sand"]
        assert status.exit_code == 0, status.output
        assert f"sand ({CLIENT_ID} @ {_SAND_URL})" in status.stdout
        assert _persist_warnings(caplog), caplog.text
        assert seed.stored_prefs()[cred.key]["alias"] is None

    def test_a_login_migrates_and_announces_once(
        self, sbplus: Sbplus, seed: Seeder, caplog: pytest.LogCaptureFixture
    ) -> None:
        cred = _legacy(seed, "prod")
        _make_cache_unwritable()

        with caplog.at_level(logging.WARNING, logger=_SDK_LOGGER):
            result = sbplus(
                "--client-id",
                "new-client",
                "--client-secret",
                CLIENT_SECRET,
                "auth",
                "login",
                "--env",
                "sand",
                input="y\nBAD\nBAD\nBAD\n",
            )

        assert result.exit_code == 1
        assert _notices(result.stderr) == [f"migrated: {cred.key} → alias 'prod'"]
        assert len(_persist_warnings(caplog)) == 1


def test_a_row_aliased_meanwhile_keeps_its_alias_and_is_not_announced(
    sbplus: Sbplus, seed: Seeder
) -> None:
    cred = _legacy(seed, "sand")
    seed.activate(cred)
    after_first_row_read(
        seed.cache_dir,
        lambda _cache: seed.prefs_row(cred.key, "sand", None, "named-meanwhile"),
        key=cred.key,
    )

    result = sbplus("auth", "status")

    assert result.exit_code == 0, result.output
    assert _notices(result.stderr) == []
    assert seed.stored_prefs()[cred.key]["alias"] == "named-meanwhile"

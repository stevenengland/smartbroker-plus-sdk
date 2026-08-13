"""Unit tests for `_cli/_credential.py` — dataclasses, enum, helpers."""

from dataclasses import dataclass

import pytest

import smartbroker_plus_sdk._cli._credential as credential_mod
from smartbroker_plus_sdk._auth._credential_prefs import (
    CredentialPreferences,
)
from smartbroker_plus_sdk._cli._credential import (
    RESERVED_BASE_URLS,
    Credential,
    CredentialEntry,
    ReservedAliasUncachedError,
    ReservedCredential,
    UnknownAliasError,
    resolve_alias,
)


class TestKeyFor:
    """AC1 — ``key_for`` byte-equals the legacy ``cache_key_for`` format.

    The legacy format (``{base_url}|{client_id}``) is locked by PRD #380's
    on-disk shape; ``key_for`` MUST produce the exact same bytes so existing
    cached prefs files keep loading (AC6 in turn depends on this).
    """

    def test_returns_base_url_pipe_client_id(self) -> None:
        cred = Credential(base_url="https://x", client_id="y")
        assert credential_mod.key_for(cred) == "https://x|y"

    def test_byte_equal_format_locked(self) -> None:
        cred = Credential(
            base_url="https://api.sand.paas.winning.wocio.de",
            client_id="my-client",
        )
        assert credential_mod.key_for(cred) == f"{cred.base_url}|{cred.client_id}"

    def test_alias_does_not_affect_key(self) -> None:
        with_alias = Credential(base_url="https://x", client_id="y", alias="dev")
        without_alias = Credential(base_url="https://x", client_id="y")
        assert credential_mod.key_for(with_alias) == credential_mod.key_for(
            without_alias
        )


class TestValidateAlias:
    """AC2 — character-set + reserved-collision guard.

    ``validate_alias`` returns ``None`` (no raise) on the accept path;
    these tests cover acceptance by exercising the call without
    ``pytest.raises``.
    """

    @pytest.mark.parametrize(
        "name",
        [
            "ok-alias.2",
            "a",
            "a_b",
            "a.b",
            "a-b",
            "1234",
            "a" * 32,
        ],
    )
    def test_accepts_allowed_set(self, name: str) -> None:
        credential_mod.validate_alias(name)

    def test_rejects_empty(self) -> None:
        with pytest.raises(ValueError):
            credential_mod.validate_alias("")

    def test_rejects_whitespace_and_uppercase(self) -> None:
        with pytest.raises(ValueError):
            credential_mod.validate_alias("My Alias")

    def test_rejects_over_length(self) -> None:
        with pytest.raises(ValueError):
            credential_mod.validate_alias("a" * 33)

    def test_rejects_pipe(self) -> None:
        with pytest.raises(ValueError):
            credential_mod.validate_alias("a|b")

    def test_rejects_slash(self) -> None:
        with pytest.raises(ValueError):
            credential_mod.validate_alias("a/b")

    def test_rejects_non_ascii(self) -> None:
        with pytest.raises(ValueError):
            credential_mod.validate_alias("café")

    def test_rejects_reserved_sand(self) -> None:
        with pytest.raises(ValueError):
            credential_mod.validate_alias("sand")

    def test_rejects_reserved_prod(self) -> None:
        with pytest.raises(ValueError):
            credential_mod.validate_alias("prod")


class TestDeriveAliasFromBaseUrl:
    """AC3 — sand/prod canonical → sand/prod; otherwise hostname."""

    def test_sand_canonical_returns_sand(self) -> None:
        result = credential_mod.derive_alias_from_base_url(
            "https://api.sand.paas.winning.wocio.de"
        )
        assert result == "sand"

    def test_prod_canonical_returns_prod(self) -> None:
        result = credential_mod.derive_alias_from_base_url(
            "https://api.prod.paas.winning.wocio.de"
        )
        assert result == "prod"

    def test_other_url_returns_hostname(self) -> None:
        result = credential_mod.derive_alias_from_base_url("https://auth.example.com")
        assert result == "auth.example.com"

    def test_custom_keycloak_url_returns_hostname(self) -> None:
        result = credential_mod.derive_alias_from_base_url(
            "https://sso.example.com/realms/x"
        )
        assert result == "sso.example.com"


class TestNextFreeAlias:
    """The shared collision-suffix policy: first claim keeps the bare name."""

    def test_returns_base_when_nothing_taken(self) -> None:
        assert credential_mod.next_free_alias("sand", []) == "sand"

    def test_returns_base_when_taken_holds_other_names(self) -> None:
        assert credential_mod.next_free_alias("sand", ["prod", "dev"]) == "sand"

    def test_suffixes_from_two_on_first_collision(self) -> None:
        assert credential_mod.next_free_alias("sand", ["sand"]) == "sand-2"

    def test_skips_over_taken_suffixes(self) -> None:
        taken = ["sand", "sand-2", "sand-3"]
        assert credential_mod.next_free_alias("sand", taken) == "sand-4"

    def test_fills_a_gap_left_by_a_freed_suffix(self) -> None:
        assert credential_mod.next_free_alias("sand", ["sand", "sand-3"]) == "sand-2"

    def test_ignores_none_entries(self) -> None:
        assert credential_mod.next_free_alias("sand", [None, "sand", None]) == "sand-2"


def _entry(
    *,
    alias: str | None = None,
    base_url: str = "https://api.example.com",
    client_id: str = "cid",
    auth_base_override: str | None = None,
) -> CredentialEntry:
    return CredentialEntry(
        cache_key=f"{base_url}|{client_id}",
        base_url=base_url,
        client_id=client_id,
        alias=alias,
        environment=None,
        auth_base_override=auth_base_override,
        is_active=False,
    )


class TestDisplayLabel:
    """AC4 — alias → hostname → cache-key fallback (preserves picker UX)."""

    def test_returns_alias_when_present(self) -> None:
        entry = _entry(alias="dev", auth_base_override="https://sso.example.com")
        assert credential_mod.display_label(entry) == "dev"

    def test_returns_hostname_when_alias_absent_but_custom_url(self) -> None:
        entry = _entry(alias=None, auth_base_override="https://sso.example.com")
        assert credential_mod.display_label(entry) == "sso.example.com"

    def test_returns_cache_key_when_neither(self) -> None:
        entry = _entry(alias=None, auth_base_override=None)
        assert credential_mod.display_label(entry) == entry.cache_key


class TestDisplayLong:
    """AC5 — canonical ``<alias> (<client-id> @ <base-url>)``."""

    def test_returns_canonical_form(self) -> None:
        entry = _entry(
            alias="dev",
            base_url="https://api.sand.paas.winning.wocio.de",
            client_id="cid-1",
        )
        result = credential_mod.display_long(entry)
        assert result == "dev (cid-1 @ https://api.sand.paas.winning.wocio.de)"

    def test_uses_alias_when_present(self) -> None:
        entry = _entry(alias="my-alias", base_url="https://x", client_id="y")
        assert credential_mod.display_long(entry) == "my-alias (y @ https://x)"


class TestReservedCredential:
    """Enum + canonical base-URL registry."""

    def test_enum_has_sand_and_prod(self) -> None:
        assert ReservedCredential.SAND.value == "sand"
        assert ReservedCredential.PROD.value == "prod"

    def test_reserved_base_urls_map_canonical(self) -> None:
        assert (
            RESERVED_BASE_URLS[ReservedCredential.SAND]
            == "https://api.sand.paas.winning.wocio.de"
        )
        assert (
            RESERVED_BASE_URLS[ReservedCredential.PROD]
            == "https://api.prod.paas.winning.wocio.de"
        )


class TestIsAliasUsed:
    """T1 — credential-alias uniqueness predicate.

    Used by the login alias-prompt path (AC4) to abort before PKCE when
    the typed alias would collide with another cached credential. Pure
    predicate over the existing alias set; the caller controls which
    entries to test against (e.g. excluding the row being upserted).
    """

    def test_returns_false_when_alias_set_empty(self) -> None:
        assert credential_mod.is_alias_used("dev", []) is False

    def test_returns_true_when_alias_present(self) -> None:
        assert credential_mod.is_alias_used("dev", ["dev", "stage"]) is True

    def test_returns_false_when_alias_absent(self) -> None:
        assert credential_mod.is_alias_used("dev", ["stage", "qa"]) is False

    def test_ignores_none_entries(self) -> None:
        assert credential_mod.is_alias_used("dev", [None, "stage"]) is False

    def test_case_sensitive(self) -> None:
        assert credential_mod.is_alias_used("Dev", ["dev"]) is False


@dataclass
class _FakePrefs:
    """Test double exposing only the ``load_all`` surface ``resolve_alias`` uses."""

    rows: dict[str, CredentialPreferences]

    def load_all(self) -> dict[str, CredentialPreferences]:
        return self.rows


@dataclass
class _FakeStores:
    """Minimal stores carrier with the ``prefs`` attribute the resolver reads."""

    prefs: _FakePrefs


def _prefs_row(
    *,
    environment: str | None = None,
    auth_base_override: str | None = None,
    alias: str | None = None,
) -> CredentialPreferences:
    return CredentialPreferences(
        schema_version=1,
        environment=environment,
        auth_base_override=auth_base_override,
        alias=alias,
    )


_SAND_URL = "https://api.sand.paas.winning.wocio.de"
_PROD_URL = "https://api.prod.paas.winning.wocio.de"


class TestResolveAliasReserved:
    """Reserved aliases resolve via canonical base-URL lookup in prefs."""

    def test_prod_alias_returns_entry_for_canonical_prod_row(self) -> None:
        key = f"{_PROD_URL}|cid-prod"
        stores = _FakeStores(
            prefs=_FakePrefs(rows={key: _prefs_row(environment="prod", alias="prod")})
        )

        entry = resolve_alias("prod", stores)

        assert entry.cache_key == key
        assert entry.base_url == _PROD_URL
        assert entry.client_id == "cid-prod"
        assert entry.alias == "prod"

    def test_sand_alias_returns_entry_for_canonical_sand_row(self) -> None:
        key = f"{_SAND_URL}|cid-sand"
        stores = _FakeStores(
            prefs=_FakePrefs(rows={key: _prefs_row(environment="sand", alias="sand")})
        )

        entry = resolve_alias("sand", stores)

        assert entry.base_url == _SAND_URL
        assert entry.alias == "sand"

    def test_reserved_alias_ignores_non_canonical_rows(self) -> None:
        """Reserved alias must match by canonical base URL, not by stored alias."""
        custom_key = "https://api.example.com|cid"
        stores = _FakeStores(
            prefs=_FakePrefs(
                rows={
                    custom_key: _prefs_row(
                        auth_base_override="https://auth.example.com",
                        alias="prod",
                    ),
                }
            )
        )

        with pytest.raises(ReservedAliasUncachedError) as exc_info:
            resolve_alias("prod", stores)
        assert _PROD_URL in str(exc_info.value)

    def test_reserved_uncached_error_embeds_canonical_url(self) -> None:
        stores = _FakeStores(prefs=_FakePrefs(rows={}))

        with pytest.raises(ReservedAliasUncachedError) as exc_info:
            resolve_alias("sand", stores)

        message = str(exc_info.value)
        assert "sand" in message
        assert _SAND_URL in message


class TestResolveAliasCustom:
    """Non-reserved aliases scan prefs rows by ``alias``."""

    def test_returns_entry_for_matching_custom_alias(self) -> None:
        key = "https://api.example.com|my-cid"
        stores = _FakeStores(
            prefs=_FakePrefs(
                rows={
                    key: _prefs_row(
                        auth_base_override="https://auth.example.com",
                        alias="my-fork",
                    ),
                }
            )
        )

        entry = resolve_alias("my-fork", stores)

        assert entry.cache_key == key
        assert entry.base_url == "https://api.example.com"
        assert entry.client_id == "my-cid"
        assert entry.alias == "my-fork"
        assert entry.auth_base_override == "https://auth.example.com"

    def test_unknown_alias_raises(self) -> None:
        stores = _FakeStores(
            prefs=_FakePrefs(
                rows={
                    "https://api.example.com|cid": _prefs_row(
                        auth_base_override="https://auth.example.com",
                        alias="other",
                    ),
                }
            )
        )

        with pytest.raises(UnknownAliasError) as exc_info:
            resolve_alias("no-such", stores)
        assert "no-such" in str(exc_info.value)

    def test_unknown_alias_against_empty_prefs(self) -> None:
        stores = _FakeStores(prefs=_FakePrefs(rows={}))

        with pytest.raises(UnknownAliasError):
            resolve_alias("anything", stores)

    def test_skips_rows_with_none_alias(self) -> None:
        """Lazy migration populates aliases; a None-alias row is treated as unmatched."""
        stores = _FakeStores(
            prefs=_FakePrefs(
                rows={
                    "https://api.example.com|cid": _prefs_row(
                        auth_base_override="https://auth.example.com",
                        alias=None,
                    ),
                }
            )
        )

        with pytest.raises(UnknownAliasError):
            resolve_alias("anything", stores)

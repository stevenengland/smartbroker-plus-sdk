"""Auth CLI subcommands — login, logout, status, use, list."""

import contextlib
import dataclasses
import logging
import time
from typing import NoReturn

import typer
from rich.console import Console
from rich.table import Table

from smartbroker_plus_sdk import (
    ActiveCredential,
    ActiveCredentialStore,
    CachedToken,
    FileTokenCache,
)
from smartbroker_plus_sdk._auth._credential_prefs import (
    CredentialPreferences,
    CredentialPreferencesStore,
)
from smartbroker_plus_sdk._auth._oauth import (
    build_authorize_url,
    generate_code_challenge,
    generate_code_verifier,
)
from smartbroker_plus_sdk._cli._client_factory import (
    clear_active_session,
    make_client,
    make_client_no_auth,
)
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli import _credential as credential_mod
from smartbroker_plus_sdk._cli import _prompts as prompts_mod
from smartbroker_plus_sdk._cli._credential import (
    Credential,
    CredentialEntry,
    ReservedAliasUncachedError,
    UnknownAliasError,
    display_label,
    display_long,
    key_for,
    resolve_alias,
)
from smartbroker_plus_sdk._cli._credential_gate import (
    reject_login_globals,
    require_any_credential,
)
from smartbroker_plus_sdk._cli._credential_resolver import (
    build_active_store,
    build_file_cache,
    build_prefs_store,
)
from smartbroker_plus_sdk._cli._environments import (
    AuthEndpoints,
    Environment,
    resolve_environment,
    resolve_custom_environment,
    resolve_redirect_uri,
)
from smartbroker_plus_sdk._cli._error_handler import cli_error_handler
from smartbroker_plus_sdk._cli._exceptions import CliConfigurationError
from smartbroker_plus_sdk._cli._factory import make_group
from smartbroker_plus_sdk._cli._oauth_browser import wait_for_authorization_code
from smartbroker_plus_sdk._cli._output import print_error, print_success
from smartbroker_plus_sdk._cli._prompts import (
    prompt_if_missing,
    select_credential,
)

auth_app = make_group(help="Authentication commands.")

_console = Console()
_err = Console(stderr=True)
_logger = logging.getLogger(__name__)


@dataclasses.dataclass(frozen=True)
class _AuthStores:
    """Bundles the three credential-related stores built from a CliContext."""

    cache: FileTokenCache
    active: ActiveCredentialStore
    prefs: CredentialPreferencesStore


def _make_stores(ctx: CliContext) -> _AuthStores:
    return _AuthStores(
        cache=build_file_cache(ctx),
        active=build_active_store(ctx),
        prefs=build_prefs_store(ctx),
    )


def _validate_environment(env_str: str) -> None:
    """Raise typer.BadParameter if env_str is not a valid Environment value."""
    try:
        Environment(env_str)
    except ValueError:
        valid = ", ".join(env_item.value for env_item in Environment)
        raise typer.BadParameter(
            f"'{env_str}' is not a valid environment. Choose from: {valid}",
            param_hint="'--env'",
        )


def _active_key(stores: _AuthStores) -> str | None:
    active = stores.active.load()
    if not active:
        return None
    return key_for(Credential(base_url=active.base_url, client_id=active.client_id))


def _entry_for_key(
    key: str,
    prefs_by_key: dict[str, CredentialPreferences],
    active_key: str | None,
) -> CredentialEntry | None:
    """Build the display entry for ``key`` from an already-loaded prefs map.

    Takes the map rather than the store so a caller iterating N keys pays
    for one ``load_all`` instead of N. Since ``load`` delegates to
    ``load_all``, a per-key read would re-parse the whole prefs file each
    time round — and, while a legacy row is still unmigrated, re-run the
    migration and rewrite the file on every iteration of what is meant to
    be a display path.
    """
    parts = key.split("|", 1)
    if len(parts) != 2:
        return None
    pref = prefs_by_key.get(key)
    if pref is None:
        return None
    return CredentialEntry(
        cache_key=key,
        base_url=parts[0],
        client_id=parts[1],
        alias=pref.alias,
        environment=pref.environment,
        auth_base_override=pref.auth_base_override,
        is_active=key == active_key,
    )


def _pick_existing_or_new(cli_ctx: CliContext, stores: _AuthStores) -> bool:
    """Show the picker if any cached credentials exist.

    Returns True if an existing credential was activated (caller should return),
    False if the user chose "Add new" or no cached credentials exist.
    """
    keys = stores.cache.keys()
    if not keys:
        return False
    active_key = _active_key(stores)
    prefs_by_key = stores.prefs.load_all()
    entries: list[CredentialEntry] = []
    for key in keys:
        entry = _entry_for_key(key, prefs_by_key, active_key)
        if entry is not None:
            entries.append(entry)
    choice = select_credential(entries)
    if choice == "new":
        return False
    _activate_or_pkce(cli_ctx, choice, stores, targeted=False)
    return True


def _exit_with_error(message: str) -> NoReturn:
    """Print ``message`` via ``print_error`` and exit 1."""
    print_error(message)
    raise typer.Exit(1)


def _maybe_replace_env_credential(
    cli_ctx: CliContext, stores: _AuthStores, environment: str
) -> bool:
    """Handle the sand/prod singleton guard.

    Returns True if the existing credential was activated (caller should return).
    """
    existing_entry = _find_env_credential(stores, environment)
    if existing_entry is None:
        return False
    requested_id = cli_ctx.client_id or existing_entry.client_id
    if requested_id == existing_entry.client_id:
        print_success(f"{environment} already configured — activating instead.")
        _activate_or_pkce(cli_ctx, existing_entry, stores, targeted=True)
        return True
    confirmed = typer.confirm(
        f"{environment.capitalize()} credential already exists"
        f" — {display_long(existing_entry)}. Replace credentials?",
        default=False,
    )
    if not confirmed:
        _exit_with_error("Aborted.")
    stores.cache.delete(existing_entry.cache_key)
    stores.prefs.delete(existing_entry.cache_key)
    return False


def _confirm_credentials_persistence(cli_ctx: CliContext) -> None:
    from smartbroker_plus_sdk import resolve_cache_dir

    cache_dir = resolve_cache_dir(flag_value=cli_ctx.cache_dir)
    tokens_path = str(cache_dir / "tokens.json")
    confirmed = typer.confirm(
        f"Credentials will be stored at {tokens_path}. Continue?",
        default=True,
    )
    if not confirmed:
        raise typer.Exit(1)


def _save_prefs(
    stores: _AuthStores,
    cli_ctx: CliContext,
    credential: Credential,
    is_custom: bool,
    alias: str,
) -> None:
    if is_custom:
        prefs = CredentialPreferences(
            schema_version=1,
            environment=None,
            auth_base_override=cli_ctx.auth_base_override,
            alias=alias,
        )
    else:
        prefs = CredentialPreferences(
            schema_version=1,
            environment=cli_ctx.environment,
            auth_base_override=None,
            alias=alias,
        )
    try:
        stores.prefs.save(key_for(credential), prefs)
    except ValueError as exc:
        print_error(str(exc))
        raise typer.Exit(1) from exc


_ALIAS_RETRY_LIMIT = 3


def _default_alias(cli_ctx: CliContext, is_custom: bool) -> str:
    """Suggest the default alias for the alias prompt.

    Named-env mode (sand/prod) returns the canonical reserved name; custom
    mode derives from the auth-base hostname.
    """
    if not is_custom and cli_ctx.environment:
        return cli_ctx.environment
    return credential_mod.derive_alias_from_base_url(cli_ctx.auth_base_override)


def _existing_aliases(stores: _AuthStores) -> list[str | None]:
    """Return the aliases on every cached prefs row.

    Calls ``load_all`` so the lazy migration of legacy ``alias=None`` rows
    runs before uniqueness checks read the alias set.
    """
    return [pref.alias for pref in stores.prefs.load_all().values()]


def _accept_or_validate(
    typed: str,
    default: str,
    is_custom: bool,
) -> str | None:
    """Return ``typed`` if it should be accepted, else ``None`` to re-prompt.

    On a named-env login, the canonical default name passes through
    unchecked — ``sand``/``prod`` are accepted there even though
    ``validate_alias`` treats them as reserved. Everything else is
    validated; format failures cause re-prompt (caller logs the error).
    """
    if typed == default and not is_custom:
        return typed
    try:
        credential_mod.validate_alias(typed)
    except ValueError as exc:
        print_error(str(exc))
        return None
    return typed


def _prompt_alias(
    cli_ctx: CliContext,
    stores: _AuthStores,
    is_custom: bool,
) -> str:
    """Prompt for the credential alias with an environment-aware default.

    Validates against ``validate_alias``; up to ``_ALIAS_RETRY_LIMIT``
    attempts. Reserved aliases typed on a custom-URL login abort early
    with a reserved-name error. Uniqueness is enforced against all
    cached prefs rows. The default suggestion is accepted as-is —
    canonical sand/prod aliases pass through unchecked because the
    reserved-name check is intentionally scoped to user-typed overrides
    on custom-URL logins.

    The suggestion steps aside to the next free name when the derived
    one is already taken, so the flow never proposes a default it would
    then reject. A name the user types is still checked for uniqueness.
    """
    reserved_values = {member.value for member in credential_mod.ReservedCredential}
    aliases_taken = _existing_aliases(stores)
    default = credential_mod.next_free_alias(
        _default_alias(cli_ctx, is_custom), aliases_taken
    )

    for _ in range(_ALIAS_RETRY_LIMIT):
        typed = typer.prompt("Alias", default=default).strip()
        if is_custom and typed in reserved_values:
            _exit_with_error(
                f"'{typed}' is a reserved alias"
                f" for the canonical {typed} environment"
            )
        chosen = _accept_or_validate(typed, default, is_custom)
        if chosen is None:
            continue
        if credential_mod.is_alias_used(chosen, aliases_taken):
            _exit_with_error(
                f"alias '{chosen}' is already used by another credential"
                " — see 'sbplus auth list'"
            )
        return chosen

    _exit_with_error("Too many invalid alias attempts; aborting.")


@auth_app.command()
@cli_error_handler
def login(  # noqa: WPS231
    ctx: typer.Context,
    env: Environment | None = typer.Option(  # noqa: WPS404
        None,
        "--env",
        help="Deployment environment (sand or prod). Overrides the global --env option.",
    ),
    manual: bool = typer.Option(  # noqa: WPS404
        False,
        "--manual",
        help=(
            "Paste the callback URL from the browser's address bar instead of"
            " waiting for it to reach the local listener."
        ),
    ),
) -> None:
    """Log in via OAuth2 PKCE browser flow."""
    cli_ctx: CliContext = ctx.obj
    if env is not None:
        cli_ctx = dataclasses.replace(cli_ctx, environment=env.value)

    stores = _make_stores(cli_ctx)
    is_custom = bool(cli_ctx.auth_base_override)
    env_flag_given = env is not None or bool(cli_ctx.environment)
    id_flag_given = bool(cli_ctx.client_id)

    # ── no-flags path: picker or onboarding ──────────────────────────────
    if not env_flag_given and not id_flag_given and not is_custom:
        if _pick_existing_or_new(cli_ctx, stores):
            return

    # ── flagged path: env or id given ────────────────────────────────────
    if cli_ctx.environment:
        _validate_environment(cli_ctx.environment)

    if not is_custom and not cli_ctx.environment:
        chosen_env = typer.prompt("Environment [sand/prod]", default="prod")
        cli_ctx = dataclasses.replace(cli_ctx, environment=chosen_env)
        _validate_environment(cli_ctx.environment)

    if is_custom:
        endpoints = resolve_custom_environment(cli_ctx.auth_base_override)
        base_url = prompt_if_missing(cli_ctx.base_url or None, "Base URL")
    else:
        endpoints = resolve_environment(Environment(cli_ctx.environment))
        base_url = cli_ctx.base_url or endpoints.api_base_url

    # ── sand/prod auto-redirect or replace-prompt ─────────────────────────
    if not is_custom and cli_ctx.environment:
        if _maybe_replace_env_credential(cli_ctx, stores, cli_ctx.environment):
            return

    client_id = prompt_if_missing(cli_ctx.client_id or None, "Client ID")
    client_secret = prompt_if_missing(
        cli_ctx.client_secret or None, "Client secret", secret=True
    )
    credential = Credential(base_url=base_url, client_id=client_id)

    if stores.cache.load(key_for(credential)) is None:
        _confirm_credentials_persistence(cli_ctx)

    alias = _prompt_alias(cli_ctx, stores, is_custom)

    resolved_ctx = dataclasses.replace(cli_ctx, client_secret=client_secret)
    _run_pkce(resolved_ctx, credential, endpoints, stores.cache, manual=manual)

    _save_prefs(stores, cli_ctx, credential, is_custom, alias)
    stores.active.save(ActiveCredential(base_url=base_url, client_id=client_id))
    entry = CredentialEntry(
        cache_key=key_for(credential),
        base_url=base_url,
        client_id=client_id,
        alias=alias,
        environment=None if is_custom else cli_ctx.environment,
        auth_base_override=cli_ctx.auth_base_override if is_custom else None,
        is_active=True,
    )
    print_success(f"Logged in as {display_long(entry)}")


def _can_prompt(cli_ctx: CliContext) -> bool:
    """Whether this run may offer the user a prompt at all."""
    return not cli_ctx.non_interactive and prompts_mod.stdin_is_tty()


def _run_pkce(
    cli_ctx: CliContext,
    credential: Credential,
    endpoints: AuthEndpoints,
    cache: FileTokenCache,
    *,
    manual: bool = False,
) -> None:
    """Execute the PKCE authorization code flow and persist the resulting token."""
    client = make_client_no_auth(cli_ctx, credential)

    verifier = generate_code_verifier()
    challenge = generate_code_challenge(verifier)
    state = generate_code_verifier()
    redirect_uri = resolve_redirect_uri(cli_ctx.redirect_uri, endpoints)

    auth_url = build_authorize_url(
        auth_base=endpoints.auth_url,
        client_id=credential.client_id,
        redirect_uri=redirect_uri,
        code_challenge=challenge,
        state=state,
    )

    _err.print("[dim]Opening browser for authentication...[/dim]")
    code = wait_for_authorization_code(
        redirect_uri=redirect_uri,
        state=state,
        auth_url=auth_url,
        manual=manual,
        interactive=_can_prompt(cli_ctx),
    )

    token_response = client.exchange_authorization_code(
        code=code,
        redirect_uri=redirect_uri,
        code_verifier=verifier,
    )

    cached_token = CachedToken.from_token_response(
        token_response,
        client_secret=cli_ctx.client_secret or None,
    )
    cache.save(key_for(credential), cached_token)


def _configured_keys(
    stores: _AuthStores,
    prefs_by_key: dict[str, CredentialPreferences],
) -> list[str]:
    """Every key that names a configured credential, cached ones first.

    A credential is configured once it has a preferences row, whether or
    not it still holds a token. Scanning the token cache alone hides rows
    whose tokens were cleared or never minted — and the store's own
    per-environment singleton rule counts those rows, so a guard that
    misses them lets the flow walk into a rejection it cannot recover
    from.
    """
    cached = list(stores.cache.keys())
    cached_set = set(cached)
    prefs_only = [key for key in prefs_by_key if key not in cached_set]
    return cached + prefs_only


def _find_env_credential(
    stores: _AuthStores, environment: str
) -> CredentialEntry | None:
    """Return the configured CredentialEntry for a named environment, or None."""
    active_key = _active_key(stores)
    prefs_by_key = stores.prefs.load_all()
    for key in _configured_keys(stores, prefs_by_key):
        pref = prefs_by_key.get(key)
        if pref is None or pref.environment != environment:
            continue
        parts = key.split("|", 1)
        if len(parts) != 2:
            continue
        return CredentialEntry(
            cache_key=key,
            base_url=parts[0],
            client_id=parts[1],
            alias=pref.alias,
            environment=pref.environment,
            auth_base_override=pref.auth_base_override,
            is_active=key == active_key,
        )
    return None


def _try_refresh(
    cli_ctx: CliContext,
    entry: CredentialEntry,
    token: CachedToken,
    cache: FileTokenCache,
) -> bool:
    """Attempt to refresh the cached token. Return True on success."""
    credential = Credential(base_url=entry.base_url, client_id=entry.client_id)
    secret = token.client_secret or ""
    refreshed_ctx = dataclasses.replace(cli_ctx, client_secret=secret)
    client = make_client_no_auth(refreshed_ctx, credential)
    client.set_credentials(
        access_token=token.access_token,
        refresh_token=token.refresh_token,
        expires_in=0,
    )
    try:
        new_token_resp = client.refresh_access_token()
    except Exception as exc:
        _logger.info("token refresh failed; falling back to PKCE: %s", exc)
        return False

    new_cached = CachedToken.from_token_response(
        new_token_resp,
        client_secret=secret or None,
    )
    cache.save(entry.cache_key, new_cached)
    return True


def _resolve_entry_endpoints(entry: CredentialEntry) -> AuthEndpoints:
    if entry.environment:
        return resolve_environment(Environment(entry.environment))
    if entry.auth_base_override:
        return resolve_custom_environment(entry.auth_base_override)
    raise CliConfigurationError(
        "No environment configured for this credential."
        " Re-authenticate via 'auth login --env …' or 'auth login --auth-base-url …'.",
    )


def _activate_or_pkce(
    cli_ctx: CliContext,
    entry: CredentialEntry,
    stores: _AuthStores,
    *,
    targeted: bool,
) -> None:
    """Activate entry: use cached tokens if valid, refresh if stale, PKCE on failure.

    Args:
        cli_ctx: The CLI context, carrying any supplied client secret.
        entry: The credential to activate.
        stores: The token, active-pointer and preferences stores.
        targeted: Whether the caller named this credential (``--env``) rather
            than picking it from the list. Only a targeted fallback considers
            the supplied secret; a picked one uses its cached secret or prompts.
    """
    cache = stores.cache
    token = cache.load(entry.cache_key)
    if token is not None and not token.is_expired():
        _set_active(stores, entry)
        print_success(f"Logged in as {display_long(entry)}")
        return

    if token is not None and token.refresh_token:
        if _try_refresh(cli_ctx, entry, token, cache):
            _set_active(stores, entry)
            print_success(f"Logged in as {display_long(entry)}")
            return

    endpoints = _resolve_entry_endpoints(entry)
    cached_secret = token.client_secret if token else None
    if targeted:
        # Supplied before cached: a rotated secret is one reason the refresh failed.
        known_secret = cli_ctx.client_secret or cached_secret
    else:
        # A picker choice is unscoped: the supplied secret may belong to another client.
        known_secret = cached_secret
    secret = prompt_if_missing(
        known_secret,
        "Client secret",
        secret=True,
        interactive=not cli_ctx.non_interactive,
    )
    pkce_ctx = dataclasses.replace(cli_ctx, client_secret=secret)
    credential = Credential(base_url=entry.base_url, client_id=entry.client_id)
    _run_pkce(pkce_ctx, credential, endpoints, cache)
    _set_active(stores, entry)
    print_success(f"Logged in as {display_long(entry)}")


def _set_active(stores: _AuthStores, entry: CredentialEntry) -> None:
    stores.active.save(
        ActiveCredential(base_url=entry.base_url, client_id=entry.client_id)
    )


def _resolve_logout_target(
    alias: str,
    stores: _AuthStores,
) -> CredentialEntry:
    """Resolve a positional ``alias`` for ``auth logout``.

    Raw cache-key shapes (containing ``|``) are rejected before any store
    lookup with the same wording as ``auth use`` (#401). Unknown or
    reserved-uncached aliases surface the resolver error verbatim.
    """
    if "|" in alias:
        _exit_with_error(
            f"'{alias}' looks like a raw cache key; "
            "auth logout accepts a credential alias — see 'sbplus auth list'"
        )
    try:
        return resolve_alias(alias, stores)
    except (UnknownAliasError, ReservedAliasUncachedError) as exc:
        _exit_with_error(str(exc))


def _wipe_all(stores: _AuthStores) -> None:
    """Delete every cache row, every prefs row, and clear the active pointer."""
    for key in stores.cache.keys():
        stores.cache.delete(key)
    for key in list(stores.prefs.load_all().keys()):
        stores.prefs.delete(key)
    stores.active.clear()


@auth_app.command()
@cli_error_handler
def logout(  # noqa: WPS213, WPS231
    ctx: typer.Context,
    alias: str | None = typer.Argument(  # noqa: WPS404
        None,
        metavar="[<alias>]",
        help=(
            "Credential alias (as shown by 'sbplus auth list') to log out. "
            "Defaults to the active credential. Mutually exclusive with --all."
        ),
    ),
    all_credentials: bool = typer.Option(  # noqa: WPS404
        False, "--all", help="Log out all cached credentials."
    ),
) -> None:
    """Log out and remove cached tokens."""
    cli_ctx: CliContext = ctx.obj
    reject_login_globals(cli_ctx)
    stores = _make_stores(cli_ctx)

    if alias is not None and all_credentials:
        print_error(
            "positional <alias> and --all are mutually exclusive — "
            "pass an alias for a single credential, or --all to wipe every cache row"
        )
        raise typer.Exit(2)

    if all_credentials:
        _wipe_all(stores)
        print_success("Logged out of all credentials")
        return

    if alias is None:
        active = stores.active.load()
        if active is None:
            print_error("No active credential to log out of")
            raise typer.Exit(1)
        entry = _active_entry(active, stores)
        _try_server_revoke(cli_ctx)
    else:
        entry = _resolve_logout_target(alias, stores)

    stores.cache.delete(entry.cache_key)

    active = stores.active.load()
    if (
        active
        and active.base_url == entry.base_url
        and active.client_id == entry.client_id
    ):
        stores.active.clear()

    print_success(f"Logged out {display_long(entry)}")


def _active_entry(
    active: ActiveCredential,
    stores: _AuthStores,
) -> CredentialEntry:
    """Return the ``CredentialEntry`` for the active credential.

    Falls back to a bare entry when no prefs row backs the active token
    (legacy/test-scaffold paths). The ``load_all`` here is what triggers
    lazy migration, so aliases land before the first read.
    """
    cache_key = key_for(
        Credential(base_url=active.base_url, client_id=active.client_id)
    )
    entry = _entry_for_key(cache_key, stores.prefs.load_all(), active_key=cache_key)
    if entry is not None:
        return entry
    return CredentialEntry(
        cache_key=cache_key,
        base_url=active.base_url,
        client_id=active.client_id,
        alias=None,
        environment=None,
        auth_base_override=None,
        is_active=True,
    )


def _resolve_status_target(
    alias: str,
    stores: _AuthStores,
) -> CredentialEntry:
    """Resolve a positional ``alias`` for the read-only status block view.

    Raw cache-key shapes (containing ``|``) are rejected before any store
    lookup with the same wording as ``auth use`` (#401). Unknown or
    reserved-uncached aliases surface the resolver error verbatim and
    exit 1. The active-credential pointer is never touched.
    """
    if "|" in alias:
        _exit_with_error(
            f"'{alias}' looks like a raw cache key; "
            "auth status accepts a credential alias — see 'sbplus auth list'"
        )
    try:
        return resolve_alias(alias, stores)
    except (UnknownAliasError, ReservedAliasUncachedError) as exc:
        _exit_with_error(str(exc))


def _print_block_view(
    entry: CredentialEntry,
    cache: FileTokenCache,
    now: float,
) -> None:
    """Print the canonical block view for ``entry``: header + token state lines."""
    _console.print(f"[bold]{display_long(entry)}[/bold]")
    token = cache.load(entry.cache_key)
    if token is None:
        _console.print(
            "[yellow]NOT_LOGGED_IN[/yellow] — token cache missing or corrupt"
        )
        return
    _console.print(f"Status: {_token_status_text(token, now)}")
    _console.print(f"Expires: {_expires_text(token, now)}")
    _console.print(f"Refresh token: {'present' if token.refresh_token else 'absent'}")


@auth_app.command()
@cli_error_handler
def status(  # noqa: WPS213, WPS231
    ctx: typer.Context,
    alias: str | None = typer.Argument(  # noqa: WPS404
        None,
        metavar="[<alias>]",
        help=(
            "Credential alias (as shown by 'sbplus auth list') to inspect. "
            "Defaults to the active credential. Read-only — the active "
            "pointer is not changed."
        ),
    ),
    all_credentials: bool = typer.Option(  # noqa: WPS404
        False, "--all", help="Show all cached credentials."
    ),
) -> None:
    """Show authentication status."""
    cli_ctx: CliContext = ctx.obj
    reject_login_globals(cli_ctx)
    stores = _make_stores(cli_ctx)
    cache = stores.cache
    store = stores.active
    now = time.time()

    if alias is not None and all_credentials:
        print_error(
            "positional <alias> and --all are mutually exclusive — "
            "pass an alias for a single credential, or --all for the table"
        )
        raise typer.Exit(2)

    if alias is not None:
        _print_block_view(_resolve_status_target(alias, stores), cache, now)
        return

    if all_credentials:
        keys = cache.keys()
        if not keys:
            _console.print("No cached credentials.")
            return
        active_key = _active_key(stores)
        prefs_by_key = stores.prefs.load_all()
        table = Table(title="Cached Credentials")
        table.add_column("Credential")
        table.add_column("Status")
        table.add_column("Expires")
        for key in keys:
            token = cache.load(key)
            if token is None:
                table.add_row(key, "[red]CORRUPT[/red]", "-")
                continue
            entry = _entry_for_key(key, prefs_by_key, active_key)
            label = key if entry is None else display_label(entry)
            status_text = _token_status_text(token, now)
            expires_text = _expires_text(token, now)
            table.add_row(label, status_text, expires_text)
        _console.print(table)
        return

    active = store.load()
    if not active:
        _console.print("[yellow]NOT_LOGGED_IN[/yellow] — run 'sbplus auth login'")
        return

    _print_block_view(_active_entry(active, stores), cache, now)


@auth_app.command(name="use")
@cli_error_handler
def use_credential(
    ctx: typer.Context,
    alias: str = typer.Argument(  # noqa: WPS404
        help="Credential alias (as shown by 'sbplus auth list') to switch to."
    ),
) -> None:
    """Switch the active credential pointer to the named alias."""
    cli_ctx: CliContext = ctx.obj
    if "|" in alias:
        print_error(
            f"'{alias}' looks like a raw cache key; "
            "auth use accepts a credential alias — see 'sbplus auth list'"
        )
        raise typer.Exit(1)

    require_any_credential(cli_ctx)
    stores = _make_stores(cli_ctx)

    try:
        entry = resolve_alias(alias, stores)
    except (UnknownAliasError, ReservedAliasUncachedError) as exc:
        print_error(str(exc))
        raise typer.Exit(1)

    stores.active.save(
        ActiveCredential(base_url=entry.base_url, client_id=entry.client_id)
    )
    print_success(f"Activated {display_long(entry)}")


@auth_app.command(name="list")
@cli_error_handler
def list_credentials(ctx: typer.Context) -> None:
    """List all cached credentials."""
    cli_ctx: CliContext = ctx.obj
    stores = _make_stores(cli_ctx)
    keys = stores.cache.keys()
    if not keys:
        _console.print("No cached credentials.")
        return
    active_key = _active_key(stores)
    prefs_by_key = stores.prefs.load_all()
    for key in keys:
        entry = _entry_for_key(key, prefs_by_key, active_key)
        label = key if entry is None else display_label(entry)
        prefix = "* " if key == active_key else "  "
        _console.print(f"{prefix}{label}")


def _token_status_text(token: CachedToken, now: float) -> str:
    if not token.is_expired(now=now, safety_margin=0):
        return "[green]VALID[/green]"
    if token.refresh_token:
        return "[yellow]EXPIRED (refresh available)[/yellow]"
    return "[red]EXPIRED[/red]"


def _expires_text(token: CachedToken, now: float) -> str:
    remaining = token.expires_at - now
    if remaining > 0:
        return f"{remaining:.0f}s remaining"
    return "expired"


def _try_server_revoke(ctx: CliContext) -> None:
    with contextlib.suppress(Exception):
        make_client(ctx).logout()
    clear_active_session()

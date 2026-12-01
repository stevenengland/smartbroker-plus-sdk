"""Auth CLI subcommands — login, logout, status, use, list."""

import dataclasses
import logging
import time
from functools import partial
from typing import Callable, NoReturn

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
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli import _client_factory as factory_mod
from smartbroker_plus_sdk._cli import _credential as credential_mod
from smartbroker_plus_sdk._cli import _prompts as prompts_mod
from smartbroker_plus_sdk._cli._credential import (
    AliasResolutionError,
    Credential,
    CredentialEntry,
    display_label,
    display_long,
    entry_for,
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
from smartbroker_plus_sdk._cli._factory import make_group
from smartbroker_plus_sdk._cli._oauth_browser import wait_for_authorization_code
from smartbroker_plus_sdk._cli._output import print_error, print_success
from smartbroker_plus_sdk._cli._refresh_bearer import refresh_bearer
from smartbroker_plus_sdk._cli._session_end import describe_session_end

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
    be a display path. A row without preferences has no entry to display.
    """
    pref = prefs_by_key.get(key)
    if pref is None:
        return None
    return entry_for(key, pref, active_key)


def _pick_existing_or_new(
    cli_ctx: CliContext, stores: _AuthStores, *, manual: bool
) -> bool:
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
    choice = prompts_mod.select_credential(entries)
    if choice == "new":
        return False
    _activate_or_pkce(cli_ctx, choice, stores, targeted=False, manual=manual)
    return True


def _exit_with_error(message: str) -> NoReturn:
    """Print ``message`` via ``print_error`` and exit 1."""
    print_error(message)
    raise typer.Exit(1)


def _maybe_replace_env_credential(
    cli_ctx: CliContext, stores: _AuthStores, environment: str, *, manual: bool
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
        _activate_or_pkce(cli_ctx, existing_entry, stores, targeted=True, manual=manual)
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


def _prefs_for(
    cli_ctx: CliContext, is_custom: bool, alias: str
) -> CredentialPreferences:
    return CredentialPreferences(
        schema_version=1,
        environment=None if is_custom else cli_ctx.environment,
        auth_base_override=cli_ctx.auth_base_override if is_custom else None,
        alias=alias,
    )


def _or_exit(store_call: Callable[[], None]) -> None:
    """Run a prefs-store call; exit 1 with the store's message if it refuses."""
    try:
        store_call()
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


_RESERVED_ALIASES = frozenset(
    member.value for member in credential_mod.ReservedCredential
)


def _alias_refusal(
    alias: str,
    cli_ctx: CliContext,
    is_custom: bool,
    aliases_taken: list[str | None],
) -> tuple[str, bool] | None:
    """Why this login refuses ``alias``, and whether a retyped name may follow.

    The one acceptance rule for every candidate — stored, derived or
    typed — checked in order: a reserved name on a custom login, then the
    alias format, which a named-env login's canonical sand/prod name is
    exempt from, then uniqueness against ``aliases_taken``. Only a format
    error invites a retry.

    Returns:
        ``None`` when the alias is accepted, else the message and whether
        the prompt may ask again.
    """
    if is_custom and alias in _RESERVED_ALIASES:
        return (
            f"'{alias}' is a reserved alias for the canonical {alias} environment",
            False,
        )
    if is_custom or alias != cli_ctx.environment:
        try:
            credential_mod.validate_alias(alias)
        except ValueError as exc:
            return str(exc), True
    if credential_mod.is_alias_used(alias, aliases_taken):
        return (
            f"alias '{alias}' is already used by another credential"
            " — see 'sbplus auth list'",
            False,
        )
    return None


def _suggested_alias(
    cli_ctx: CliContext,
    current: str | None,
    is_custom: bool,
    aliases_taken: list[str | None],
) -> str | None:
    """The credential's ``current`` alias on a re-login, else a free derived one.

    Neither is guaranteed to pass: the legacy migration derives names
    without the length limit, the prefs file takes any string, and a
    hostname such as an IPv6 literal is no valid alias at all. Each
    candidate is offered only when ``_alias_refusal`` accepts it, and
    ``None`` — no default, so the user must type one — when neither is.
    The prompt thus never proposes a default it then refuses.
    """
    derived = credential_mod.next_free_alias(
        _default_alias(cli_ctx, is_custom),
        aliases_taken,
        max_length=credential_mod.ALIAS_MAX_LENGTH,
    )
    for candidate in (current, derived):
        if candidate and not _alias_refusal(
            candidate, cli_ctx, is_custom, aliases_taken
        ):
            return candidate
    return None


def _prompt_alias(
    cli_ctx: CliContext,
    stores: _AuthStores,
    own_key: str,
    is_custom: bool,
) -> str:
    """Prompt for the credential alias with an environment-aware default.

    Validates against ``validate_alias``; up to ``_ALIAS_RETRY_LIMIT``
    attempts. Reserved aliases typed on a custom-URL login abort early
    with a reserved-name error. Uniqueness is enforced against every
    cached prefs row but ``own_key``'s, the row this login upserts. A
    named-env login accepts its canonical sand/prod name, which
    ``validate_alias`` alone would refuse as reserved.

    A re-login is offered its current alias when that alias passes and
    is free. Otherwise the suggestion is the derived name, cut to the
    length limit and stepped aside to the next free variant when taken,
    and no default at all when that too would be refused, so the flow
    never proposes a default it would then reject. Every candidate,
    typed ones included, goes through ``_alias_refusal``.
    """
    # load_all runs the lazy migration of legacy alias=None rows first.
    rows = stores.prefs.load_all()
    own = rows.pop(own_key, None)
    aliases_taken = [pref.alias for pref in rows.values()]
    current = own.alias if own else None
    default = _suggested_alias(cli_ctx, current, is_custom, aliases_taken)

    for _ in range(_ALIAS_RETRY_LIMIT):
        typed = typer.prompt("Alias", default=default).strip()
        refusal = _alias_refusal(typed, cli_ctx, is_custom, aliases_taken)
        if refusal is None:
            return typed
        message, may_retry = refusal
        if not may_retry:
            _exit_with_error(message)
        print_error(message)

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
        if _pick_existing_or_new(cli_ctx, stores, manual=manual):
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
        base_url = prompts_mod.prompt_if_missing(cli_ctx.base_url or None, "Base URL")
    else:
        endpoints = resolve_environment(Environment(cli_ctx.environment))
        base_url = cli_ctx.base_url or endpoints.api_base_url

    # ── sand/prod auto-redirect or replace-prompt ─────────────────────────
    if not is_custom and cli_ctx.environment:
        if _maybe_replace_env_credential(
            cli_ctx, stores, cli_ctx.environment, manual=manual
        ):
            return

    client_id = prompts_mod.prompt_if_missing(cli_ctx.client_id or None, "Client ID")
    client_secret = prompts_mod.prompt_if_missing(
        cli_ctx.client_secret or None, "Client secret", secret=True
    )
    credential = Credential(base_url=base_url, client_id=client_id)
    key = key_for(credential)

    if stores.cache.load(key) is None:
        _confirm_credentials_persistence(cli_ctx)

    alias = _prompt_alias(cli_ctx, stores, key, is_custom)
    prefs = _prefs_for(cli_ctx, is_custom, alias)
    _or_exit(partial(stores.prefs.check_admission, key, prefs))

    resolved_ctx = dataclasses.replace(cli_ctx, client_secret=client_secret)
    _run_pkce(resolved_ctx, credential, endpoints, stores.cache, manual=manual)

    _or_exit(partial(stores.prefs.save, key, prefs))
    stores.active.save(ActiveCredential(base_url=base_url, client_id=client_id))
    entry = CredentialEntry(
        cache_key=key,
        base_url=base_url,
        client_id=client_id,
        alias=alias,
        environment=None if is_custom else cli_ctx.environment,
        auth_base_override=cli_ctx.auth_base_override if is_custom else None,
        is_active=True,
    )
    _announce_login(entry)


def _announce_login(entry: CredentialEntry) -> None:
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
    manual: bool,
) -> None:
    """Execute the PKCE authorization code flow and persist the resulting token."""
    client = factory_mod.make_client_no_auth(
        credential, endpoints, cli_ctx.client_secret, cli_ctx.timeout
    )

    verifier = generate_code_verifier()
    challenge = generate_code_challenge(verifier)
    state = generate_code_verifier()
    redirect_uri = resolve_redirect_uri(cli_ctx.redirect_uri, endpoints)

    auth_url = build_authorize_url(
        endpoints,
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
        return entry_for(key, pref, active_key)
    return None


def _try_refresh(
    cli_ctx: CliContext,
    entry: CredentialEntry,
    token: CachedToken,
    cache: FileTokenCache,
    client_secret: str,
) -> bool:
    """Refresh as ``auth refresh`` does; return False on any failure.

    Login falls back to PKCE rather than surfacing the failure.
    """
    try:
        refresh_bearer(cli_ctx, entry, token, cache, client_secret=client_secret)
    except Exception as exc:
        _logger.info("token refresh failed; falling back to PKCE: %s", exc)
        return False
    return True


def _activate_or_pkce(
    cli_ctx: CliContext,
    entry: CredentialEntry,
    stores: _AuthStores,
    *,
    targeted: bool,
    manual: bool,
) -> None:
    """Activate entry: use cached tokens if valid, refresh if stale, PKCE on failure.

    Args:
        cli_ctx: The CLI context, carrying any supplied client secret.
        entry: The credential to activate.
        stores: The token, active-pointer and preferences stores.
        targeted: Whether the caller named this credential (``--env``) rather
            than picking it from the list. Only a targeted refresh or fallback
            considers the supplied secret; a picked one refreshes with its
            cached secret, and its fallback uses that secret or prompts.
        manual: Whether ``login --manual`` asked for the paste prompt at once.
    """
    cache = stores.cache
    token = cache.load(entry.cache_key)
    if token is not None and not token.is_expired():
        _set_active(stores, entry)
        _announce_login(entry)
        return

    cached_secret = token.client_secret if token else None
    if targeted:
        # Supplied before cached: a rotated secret is one reason a refresh fails.
        known_secret = cli_ctx.client_secret or cached_secret
    else:
        # A picker choice is unscoped: the supplied secret may belong to another client.
        known_secret = cached_secret

    if token is not None and token.refresh_token:
        if _try_refresh(cli_ctx, entry, token, cache, known_secret or ""):
            _set_active(stores, entry)
            _announce_login(entry)
            return

    endpoints = factory_mod.stored_endpoints(entry)
    secret = prompts_mod.prompt_if_missing(
        known_secret,
        "Client secret",
        secret=True,
        interactive=not cli_ctx.non_interactive,
    )
    pkce_ctx = dataclasses.replace(cli_ctx, client_secret=secret)
    credential = Credential(base_url=entry.base_url, client_id=entry.client_id)
    _run_pkce(pkce_ctx, credential, endpoints, cache, manual=manual)
    _set_active(stores, entry)
    _announce_login(entry)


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
    except AliasResolutionError as exc:
        _exit_with_error(str(exc))


def _wipe_all(cli_ctx: CliContext, stores: _AuthStores) -> None:
    """Revoke and delete every cache row, every prefs row, and the active pointer."""
    prefs_by_key = stores.prefs.load_all()
    active_key = _active_key(stores)
    entries = [
        entry_for(key, prefs_by_key.get(key), active_key)
        for key in _configured_keys(stores, prefs_by_key)
    ]
    _log_out_of(cli_ctx, entries, stores.cache)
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
        _wipe_all(cli_ctx, stores)
        print_success("Logged out of all credentials")
        return

    active_key = _active_key(stores)
    if alias is None:
        if active_key is None:
            print_error("No active credential to log out of")
            raise typer.Exit(1)
        target_key = active_key
    else:
        target_key = _resolve_logout_target(alias, stores).cache_key
    entry = entry_for(target_key, stores.prefs.load_all().get(target_key), active_key)
    _log_out_of(cli_ctx, [entry], stores.cache)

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

    The ``load_all`` here is what triggers lazy migration, so aliases land
    before the first read.
    """
    cache_key = key_for(
        Credential(base_url=active.base_url, client_id=active.client_id)
    )
    return entry_for(cache_key, stores.prefs.load_all().get(cache_key), cache_key)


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
    except AliasResolutionError as exc:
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
    _console.print(
        f"Session ends: {describe_session_end(token.refresh_expires_at, now)}"
    )


def _print_checked_block_view(
    cli_ctx: CliContext,
    entry: CredentialEntry,
    cache: FileTokenCache,
    now: float,
) -> None:
    """Print ``entry``'s block view unless a selector names another server."""
    factory_mod.reject_selector_conflict(cli_ctx, entry)
    _print_block_view(entry, cache, now)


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
        _print_checked_block_view(
            cli_ctx, _resolve_status_target(alias, stores), cache, now
        )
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
        table.add_column("Session ends")
        for key in keys:
            token = cache.load(key)
            if token is None:
                table.add_row(key, "[red]CORRUPT[/red]", "-", "-")
                continue
            entry = _entry_for_key(key, prefs_by_key, active_key)
            label = key if entry is None else display_label(entry)
            status_text = _token_status_text(token, now)
            expires_text = _expires_text(token, now)
            session_text = describe_session_end(token.refresh_expires_at, now)
            table.add_row(label, status_text, expires_text, session_text)
        _console.print(table)
        return

    active = store.load()
    if not active:
        _console.print("[yellow]NOT_LOGGED_IN[/yellow] — run 'sbplus auth login'")
        return

    _print_checked_block_view(cli_ctx, _active_entry(active, stores), cache, now)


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
    except AliasResolutionError as exc:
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


def _log_out_of(
    cli_ctx: CliContext,
    entries: list[CredentialEntry],
    cache: FileTokenCache,
) -> None:
    """Revoke each cached target at its own server and remove its token.

    Every selector, then every supplied secret, is checked before the first
    revocation, so a refusal leaves every credential in place rather than
    half the list removed. Logout binds no secret, so a supplied one must be
    each cached target's own.
    """
    for entry in entries:
        factory_mod.reject_selector_conflict(cli_ctx, entry)
    targets: list[tuple[CredentialEntry, CachedToken, str]] = []
    for entry in entries:
        token = cache.load(entry.cache_key)
        if token is not None:
            secret = factory_mod.bound_secret(
                entry,
                supplied=cli_ctx.client_secret,
                cached=token.client_secret,
                offer_rotation=False,
            )
            targets.append((entry, token, secret))
    for entry, token, secret in targets:
        _revoke(cli_ctx, entry, token, secret)
        cache.delete(entry.cache_key)


def _revoke(
    cli_ctx: CliContext,
    entry: CredentialEntry,
    token: CachedToken,
    client_secret: str,
) -> None:
    """End the server session behind ``entry``; warn on stderr if that fails.

    Builds a bare client rather than going through ``make_client``: logout
    needs no valid bearer, and the near-end notice that ``make_client``
    prints would tell the user to log out while they are doing so. Any
    failure is reported and swallowed, because the caller removes the
    credential locally regardless. That includes the configuration errors
    ``make_cached_client`` raises when no client secret or no authorization
    server is known for ``entry``: there is nothing to revoke with, so they
    become the warning by design.
    """
    try:
        factory_mod.make_cached_client(
            entry,
            token,
            client_secret=client_secret,
            timeout=cli_ctx.timeout,
        ).logout()
    except Exception as exc:
        _err.print(
            f"Warning: could not end the server session for "
            f"{display_long(entry)}: {str(exc).rstrip('.')}."
            " The local credential is removed anyway.",
            markup=False,
        )

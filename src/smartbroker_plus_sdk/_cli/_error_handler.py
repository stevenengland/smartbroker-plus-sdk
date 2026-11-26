"""CLI error handler — maps SDK exceptions to Rich error blocks and exit codes."""

import contextlib
import functools
import logging
from typing import Any, Callable, Optional, TypeVar

import typer
from rich.console import Console
from rich.markup import escape

from smartbroker_plus_sdk._auth._oauth import (
    build_authorize_url,
    generate_code_challenge,
    generate_code_verifier,
)
from smartbroker_plus_sdk._cli import _client_factory as _factory
from smartbroker_plus_sdk._cli import _prompts
from smartbroker_plus_sdk._cli._session_end import RECOVERY_STEPS
from smartbroker_plus_sdk._cli._exceptions import CliConfigurationError
from smartbroker_plus_sdk._cli._environments import resolve_redirect_uri
from smartbroker_plus_sdk._cli._not_configured_error import NotConfiguredError
from smartbroker_plus_sdk._cli._oauth_browser import wait_for_authorization_code
from smartbroker_plus_sdk._exceptions import AuthenticationError, AuthorizationError
from smartbroker_plus_sdk._exceptions import AuthorizationCodeRejectedError
from smartbroker_plus_sdk._cli._credential_session_ended_error import (
    CredentialSessionEndedError,
)
from smartbroker_plus_sdk._exceptions import NotFoundError, SessionInvalidError
from smartbroker_plus_sdk._exceptions import NetworkError, ResponseParseError
from smartbroker_plus_sdk._exceptions import RetryExhaustedError, ServerError
from smartbroker_plus_sdk._exceptions import SmartbrokerApiError
from smartbroker_plus_sdk._exceptions import PriceQueryFailedError
from smartbroker_plus_sdk._exceptions import ValidationError, _extract_violations

_err = Console(stderr=True)
logger = logging.getLogger(__name__)

_CommandFunc = TypeVar("_CommandFunc", bound=Callable[..., Any])
_Entry = TypeVar("_Entry")

_EXIT_CODES: dict[type, int] = {
    CliConfigurationError: 2,
    NotConfiguredError: 2,
    AuthenticationError: 2,
    AuthorizationError: 2,
    NotFoundError: 3,
    ValidationError: 4,
    ServerError: 5,
    RetryExhaustedError: 7,
    NetworkError: 8,
    ResponseParseError: 9,
    PriceQueryFailedError: 10,
    SessionInvalidError: 11,
}

_LABELS: dict[type, str] = {
    CliConfigurationError: "Configuration Error",
    AuthorizationCodeRejectedError: "Authorization Code Rejected",
    SessionInvalidError: "Session Expired",
    AuthenticationError: "Authentication Error",
    AuthorizationError: "Authorization Error",
    NotFoundError: "Not Found",
    ValidationError: "Validation Error",
    ServerError: "Server Error",
    RetryExhaustedError: "Retry Exhausted",
    NetworkError: "Network Error",
    ResponseParseError: "Response Parse Error",
    PriceQueryFailedError: "Price Query Failed",
}

_SESSION_EXPIRED_MESSAGE = f"Your session has ended. {RECOVERY_STEPS}"
_CODE_REJECTED_MESSAGE = (
    "The authorization server refused the authorization code,"
    " so the login did not complete."
)


_OAUTH_GUIDANCE: dict[type, str] = {
    AuthorizationCodeRejectedError: _CODE_REJECTED_MESSAGE,
    SessionInvalidError: _SESSION_EXPIRED_MESSAGE,
}


def _presentation_for(
    policy: dict[type, _Entry],
    exc: BaseException,
    fallback: _Entry,
) -> _Entry:
    """Resolve *exc*'s entry in a presentation *policy* along its MRO.

    Each policy above is keyed by the most specific exception class it
    has an opinion about, and the walk lets every subclass inherit that
    opinion. This is why the policies may hold different sets of keys
    without any of them restating an inherited value — a new exception
    needs an entry only where it actually differs from its parent.

    Args:
        policy: One of the per-exception presentation policies.
        exc: The exception being rendered.
        fallback: The value for an exception no policy entry covers.

    Returns:
        The nearest entry along ``type(exc).__mro__``, else *fallback*.
    """
    for exc_cls in type(exc).__mro__:
        entry = policy.get(exc_cls)
        if entry is not None:
            return entry
    return fallback


def _oauth_message_for(exc: BaseException) -> str:
    """Our guidance for a token-endpoint failure, trailed by the server's words.

    The authorization server's ``error: description`` pair trails our own
    sentence in parentheses so the user sees both. Only our own sentence is
    styled — the server's words are escaped so that bracketed vendor text
    reaches the user as written instead of being read as console markup.
    An ended session carries those words apart from the library's recovery
    clause, which is left out because our sentence already names the
    commands that recover it.

    Args:
        exc: The exception being rendered.

    Returns:
        The composed message, or an empty string when *exc* is not an
        OAuth token-endpoint failure.
    """
    if isinstance(exc, CredentialSessionEndedError):
        guidance = exc.recovery
    else:
        guidance = _presentation_for(_OAUTH_GUIDANCE, exc, "")
    if not guidance:
        return ""
    server_words = escape(_server_words(exc))
    return f"{guidance} ({server_words})" if server_words else guidance


def _server_words(exc: BaseException) -> str:
    """The authorization server's own words, without the library's advice."""
    if isinstance(exc, SessionInvalidError) and exc.server_message is not None:
        return exc.server_message
    return str(exc)


def _exit_code_for(exc: BaseException) -> int:
    return _presentation_for(_EXIT_CODES, exc, 1)


def _label_for(exc: BaseException) -> str:
    return _presentation_for(_LABELS, exc, "Error")


def _status_for(exc: SmartbrokerApiError) -> Optional[int]:
    """Return the HTTP status worth showing for *exc*, if it has one.

    An exhausted retry has no status of its own, so its final attempt's
    is used. The wire status wins; the problem document's status is the
    fallback for an exception built without one.

    Args:
        exc: The SDK exception being rendered.

    Returns:
        The status to display, or ``None`` when there is none.
    """
    source = exc.last_error if isinstance(exc, RetryExhaustedError) else exc
    if source.status_code is not None:
        return source.status_code
    if source.problem_detail:
        return source.problem_detail.status
    return None


def _render_last_error(final: SmartbrokerApiError) -> None:
    """Print how the final attempt of an exhausted retry ended."""
    message = escape(str(final) or repr(final))
    _err.print(f"  last error: {_label_for(final)}: {message}")


def _render_error(exc: BaseException, verbose: int = 0) -> None:
    if isinstance(exc, NotConfiguredError) and not isinstance(
        exc, CliConfigurationError
    ):
        _err.print(str(exc))
        return
    label = _label_for(exc)
    oauth_message = _oauth_message_for(exc)
    message = oauth_message or str(exc) or repr(exc)
    _err.print(f"\n[bold red]{label}:[/bold red] {message}")
    if isinstance(exc, RetryExhaustedError):
        _render_last_error(exc.last_error)
    if isinstance(exc, SessionInvalidError) and verbose >= 1:
        _err.print(f"  [dim]cause:[/dim] {exc.cause.value}")
    if not isinstance(exc, SmartbrokerApiError):
        return
    pd = exc.problem_detail
    if pd:
        if pd.message_key:
            _err.print(f"  message key: {escape(pd.message_key)}")
        violations = _extract_violations(pd)
        if violations:
            _err.print("  violations:")
            for attr, msg in violations:
                _err.print(f"    {attr}: {msg}")
    if verbose < 1:
        return
    status = _status_for(exc)
    if status is not None:
        _err.print(f"  [dim]status:[/dim] {status}")
    if pd and pd.detail:
        _err.print(f"  [dim]detail:[/dim] {pd.detail}")


def _persist_session_if_active() -> None:
    session = _factory.get_active_session()
    if session is None:
        return
    with contextlib.suppress(Exception):
        _factory.persist_tokens(*session)


def _reauth_oauth() -> None:
    """Re-run the browser login flow and persist fresh tokens into the active session."""
    session = _factory.get_active_session()
    if session is None:
        return
    client, cli_ctx, credential = session

    verifier = generate_code_verifier()
    challenge = generate_code_challenge(verifier)
    state = generate_code_verifier()

    endpoints = _factory._resolve_endpoints_or_raise(cli_ctx, credential=credential)
    redirect_uri = resolve_redirect_uri(cli_ctx.redirect_uri, endpoints)
    auth_url = build_authorize_url(
        auth_base=endpoints.auth_url,
        client_id=credential.client_id,
        redirect_uri=redirect_uri,
        code_challenge=challenge,
        state=state,
    )

    logger.info("auto-relogin: refresh token expired, re-running browser flow")
    _err.print("[dim]Session expired — re-authenticating...[/dim]")
    code = wait_for_authorization_code(
        redirect_uri=redirect_uri,
        state=state,
        auth_url=auth_url,
        interactive=not cli_ctx.non_interactive and _prompts.stdin_is_tty(),
    )
    client.exchange_authorization_code(
        code=code,
        redirect_uri=redirect_uri,
        code_verifier=verifier,
    )
    _factory.persist_tokens(client, cli_ctx, credential)


def _run_with_retry(
    func: Callable[..., Any],
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
    *,
    non_interactive: bool = False,
) -> Any:
    """Run *func* once; on token-expiry, re-authenticate and retry once.

    Re-authenticating opens a browser, so only an interactive run does it:
    without a terminal on stdin, or under ``--non-interactive``, an ended
    session maps straight through to its exit code.

    """
    try:
        return func(*args, **kwargs)
    except SessionInvalidError:
        if non_interactive or not _prompts.stdin_is_tty():
            raise
        _reauth_oauth()

    return func(*args, **kwargs)


def cli_error_handler(func: _CommandFunc) -> _CommandFunc:
    """Decorator that wraps a Typer command with error handling."""

    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        ctx = kwargs.get("ctx")
        verbose = 0
        non_interactive = False
        if ctx and hasattr(ctx, "obj") and ctx.obj:
            verbose = getattr(ctx.obj, "verbose", 0)
            non_interactive = getattr(ctx.obj, "non_interactive", False)
        scope = _factory.open_session_scope()
        try:
            return _run_with_retry(func, args, kwargs, non_interactive=non_interactive)
        except KeyboardInterrupt:
            _err.print("\n[dim]Interrupted[/dim]")
            raise typer.Exit(130)
        except (typer.Exit, typer.BadParameter):
            raise
        except Exception as exc:
            _render_error(exc, verbose)
            raise typer.Exit(_exit_code_for(exc))
        finally:
            _persist_session_if_active()
            _factory.close_session_scope(scope)

    return wrapper  # type: ignore[return-value]

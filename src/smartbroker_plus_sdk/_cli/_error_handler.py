"""CLI error handler — maps SDK exceptions to Rich error blocks and exit codes."""

import functools
import logging
import sys
from typing import Any, Callable, TypeVar

import typer
from rich.console import Console

from smartbroker_plus_sdk._auth._oauth import (
    build_authorize_url,
    generate_code_challenge,
    generate_code_verifier,
)
from smartbroker_plus_sdk._cli import _client_factory as _factory
from smartbroker_plus_sdk._cli._oauth_browser import wait_for_authorization_code
from smartbroker_plus_sdk._exceptions import AuthenticationError, AuthorizationError
from smartbroker_plus_sdk._exceptions import NotFoundError, RefreshTokenExpiredError
from smartbroker_plus_sdk._exceptions import RetryExhaustedError, ServerError
from smartbroker_plus_sdk._exceptions import SmartbrokerApiError, TwoFactorError
from smartbroker_plus_sdk._exceptions import TwoFactorTokenExpiredError, ValidationError
from smartbroker_plus_sdk._exceptions import _extract_violations

_err = Console(stderr=True)
logger = logging.getLogger(__name__)

_CommandFunc = TypeVar("_CommandFunc", bound=Callable[..., Any])

_EXIT_CODES: dict[type, int] = {
    AuthenticationError: 2,
    AuthorizationError: 2,
    NotFoundError: 3,
    ValidationError: 4,
    ServerError: 5,
    TwoFactorError: 6,
    RetryExhaustedError: 7,
}

_LABELS: dict[type, str] = {
    RefreshTokenExpiredError: "Session Expired",
    AuthenticationError: "Authentication Error",
    AuthorizationError: "Authorization Error",
    NotFoundError: "Not Found",
    ValidationError: "Validation Error",
    ServerError: "Server Error",
    TwoFactorError: "2FA Error",
    RetryExhaustedError: "Retry Exhausted",
}

_REFRESH_EXPIRED_MESSAGE = (
    "Your session has expired. Run 'sbplus auth login' to sign in again."
)


def _exit_code_for(exc: BaseException) -> int:
    for exc_cls in type(exc).__mro__:
        code = _EXIT_CODES.get(exc_cls)
        if code is not None:
            return code
    return 1


def _label_for(exc: BaseException) -> str:
    for exc_cls in type(exc).__mro__:
        label = _LABELS.get(exc_cls)
        if label is not None:
            return label
    return "Error"


def _render_error(exc: BaseException, verbose: int = 0) -> None:
    label = _label_for(exc)
    if isinstance(exc, RefreshTokenExpiredError):
        message = _REFRESH_EXPIRED_MESSAGE
    else:
        message = str(exc) or repr(exc)
    _err.print(f"\n[bold red]{label}:[/bold red] {message}")
    if isinstance(exc, SmartbrokerApiError) and exc.problem_detail:
        pd = exc.problem_detail
        violations = _extract_violations(pd)
        if violations:
            _err.print("  violations:")
            for attr, msg in violations:
                _err.print(f"    {attr}: {msg}")
        if verbose >= 1:
            if pd.status:
                _err.print(f"  [dim]status:[/dim] {pd.status}")
            if pd.detail:
                _err.print(f"  [dim]detail:[/dim] {pd.detail}")


def _stdin_is_tty() -> bool:
    """Return True when stdin is a real terminal (guards interactive retries)."""
    return sys.stdin.isatty()


def _persist_session_if_active() -> None:
    session = _factory.get_active_session()
    if session is None:
        return
    try:
        _factory.persist_tokens(*session)
    except Exception:
        pass


def _reauth_oauth() -> None:
    """Re-run the browser login flow and persist fresh tokens into the active session."""
    session = _factory.get_active_session()
    if session is None:
        return
    client, cli_ctx, account = session

    verifier = generate_code_verifier()
    challenge = generate_code_challenge(verifier)
    state = generate_code_verifier()

    endpoints = _factory._resolve_endpoints_or_raise(cli_ctx)
    auth_url = build_authorize_url(
        auth_base=endpoints.auth_url,
        client_id=account.client_id,
        redirect_uri=cli_ctx.redirect_uri,
        code_challenge=challenge,
        state=state,
    )

    logger.info("auto-relogin: refresh token expired, re-running browser flow")
    _err.print("[dim]Session expired — re-authenticating...[/dim]")
    code = wait_for_authorization_code(
        redirect_uri=cli_ctx.redirect_uri,
        state=state,
        auth_url=auth_url,
    )
    token_response = client.exchange_authorization_code(
        code=code,
        redirect_uri=cli_ctx.redirect_uri,
        code_verifier=verifier,
    )
    client.set_credentials(
        access_token=token_response.access_token,
        refresh_token=token_response.refresh_token or "",
        expires_in=token_response.expires_in,
    )
    _factory.persist_tokens(client, cli_ctx, account)


def _run_with_retry(
    func: Callable[..., Any],
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
) -> Any:
    """Run *func* once; on token-expiry, re-authenticate and retry once."""
    try:
        return func(*args, **kwargs)
    except RefreshTokenExpiredError:
        if not _stdin_is_tty():
            raise
        _reauth_oauth()
    except TwoFactorTokenExpiredError:
        if not _stdin_is_tty():
            raise
        logger.info("auto-relogin: 2fa token expired, retrying once")
        _err.print("[dim]2FA token expired — re-acquiring...[/dim]")

    return func(*args, **kwargs)


def cli_error_handler(func: _CommandFunc) -> _CommandFunc:
    """Decorator that wraps a Typer command with error handling."""

    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        ctx = kwargs.get("ctx")
        verbose = 0
        if ctx and hasattr(ctx, "obj") and ctx.obj:
            verbose = getattr(ctx.obj, "verbose", 0)
        try:
            return _run_with_retry(func, args, kwargs)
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

    return wrapper  # type: ignore[return-value]

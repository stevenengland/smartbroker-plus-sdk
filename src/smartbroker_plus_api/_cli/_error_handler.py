"""CLI error handler — maps SDK exceptions to Rich error blocks and exit codes."""

import functools
from typing import Any, Callable, TypeVar

import typer
from rich.console import Console

from smartbroker_plus_api._cli import _client_factory as _factory
from smartbroker_plus_api._exceptions import (
    AuthenticationError,
    AuthorizationError,
    NotFoundError,
    RetryExhaustedError,
    ServerError,
    SmartbrokerApiError,
    TwoFactorError,
    ValidationError,
)

_err = Console(stderr=True)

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
    AuthenticationError: "Authentication Error",
    AuthorizationError: "Authorization Error",
    NotFoundError: "Not Found",
    ValidationError: "Validation Error",
    ServerError: "Server Error",
    TwoFactorError: "2FA Error",
    RetryExhaustedError: "Retry Exhausted",
}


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
    message = str(exc) or repr(exc)
    _err.print(f"\n[bold red]{label}:[/bold red] {message}")
    if verbose >= 1 and isinstance(exc, SmartbrokerApiError) and exc.problem_detail:
        pd = exc.problem_detail
        if pd.status:
            _err.print(f"  [dim]status:[/dim] {pd.status}")
        if pd.detail:
            _err.print(f"  [dim]detail:[/dim] {pd.detail}")


def _persist_session_if_active() -> None:
    session = _factory.get_active_session()
    if session is None:
        return
    try:
        _factory.persist_tokens(*session)
    except Exception:
        pass


def cli_error_handler(func: _CommandFunc) -> _CommandFunc:
    """Decorator that wraps a Typer command with error handling."""

    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        ctx = kwargs.get("ctx")
        verbose = 0
        if ctx and hasattr(ctx, "obj") and ctx.obj:
            verbose = getattr(ctx.obj, "verbose", 0)
        try:
            return func(*args, **kwargs)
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

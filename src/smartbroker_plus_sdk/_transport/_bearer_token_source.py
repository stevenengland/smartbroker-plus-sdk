"""Callable shapes the bearer policies draw their access token from.

Both aliases live outside the generated policy twin because the sync shape
is not a token rename of the async one: ``Awaitable[str]`` becomes ``str``.
"""

from collections.abc import Awaitable, Callable

BearerTokenSource = Callable[[], str]
AsyncBearerTokenSource = Callable[[], Awaitable[str]]

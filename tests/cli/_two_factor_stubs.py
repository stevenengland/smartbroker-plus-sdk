"""The one place a CLI test stubs the command layer's authorisation lookup.

Every guarded `sbplus` command resolves an authorisation source before it
talks to the API. Almost no CLI test asserts anything about that resolution —
it stubs it so the command under test can reach the behaviour the test is
actually about. Three copies of the same stub had grown across the render
modules, and the command modules inlined it another thirty-odd times.

Stating it once here means a test names the mechanism only when the mechanism
is what it asserts, and a later change to the resolution has one call site in
the test suite instead of three dozen.
"""

from __future__ import annotations

from types import ModuleType

import pytest
from mockito import verify, when

from smartbroker_plus_sdk._cli._two_factor_resolver import TWO_FACTOR_MISSING_POINTER
from smartbroker_plus_sdk._cli._not_configured_error import NotConfiguredError

DEFAULT_TOKEN_ID = "tok-123"

_SWITCH = "TWO_FACTOR_ENABLED"


def stub_order_authorisation(
    command_module: ModuleType,
    token_id: str = DEFAULT_TOKEN_ID,
) -> None:
    """Make ``command_module`` resolve to a source handing back ``token_id``."""
    when(command_module).resolve_two_factor_source(...).thenReturn(lambda _: token_id)


def stub_unavailable_order_authorisation(command_module: ModuleType) -> None:
    """Make ``command_module`` fail resolution the way an unconfigured host does."""
    when(command_module).resolve_two_factor_source(...).thenRaise(
        NotConfiguredError(TWO_FACTOR_MISSING_POINTER)
    )


def verify_order_authorisation_resolved(command_module: ModuleType) -> None:
    """Assert the command consulted ``command_module``'s resolution once."""
    verify(command_module).resolve_two_factor_source(...)


def disable_two_factor(monkeypatch: pytest.MonkeyPatch, module: ModuleType) -> None:
    """Select, for ``module``, the release in which the 2FA step is switched off.

    Each module that branches on the migration reads the switch through its
    own import, which is what the architecture invariants require of it. A
    test therefore names the module whose branch it is exercising.
    """
    monkeypatch.setattr(module, _SWITCH, False)  # mockito-allow: module attr

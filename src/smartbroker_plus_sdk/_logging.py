"""Shared SDK logging configuration.

Three verbosity tiers, applied by :func:`apply_tier`. Reached through two
entry points: the CLI verbosity flag (``_cli/_logging_setup.py``) and
library-mode configuration. Both resolve a tier and delegate here, so the
handler attachment and level mapping have a single home outside ``_cli``.

* Tier 1 (``-v`` / ``SBP_LOG=info``): attach a stderr handler, lift the
  SDK parent logger (``smartbroker_plus_sdk``) to ``INFO`` so
  operator-meaningful events surface (user aborts, PKCE fallback), and
  put the existing concise transport logger
  (``smartbroker_plus_sdk._transport._http_transport``) at ``DEBUG``.
  Full wire dumps still require tier 2 — the ``_logging_transport``
  logger inherits the parent's ``INFO`` level and is therefore quiet at
  this tier.
* Tier 2 (``-vv`` / ``SBP_LOG=debug``): set the SDK parent logger to
  ``DEBUG`` so all SDK loggers (including the new ``_logging_transport``)
  emit records, producing the full wire dump.
* Tier 3 (``-vvv`` / ``SBP_LOG=trace``): also set the module-level
  body-limit default to ``None`` (unlimited), and raise the third-party
  ``httpx`` and ``httpcore`` loggers to ``DEBUG`` so connection-pool and
  HTTP/2-frame events surface alongside the SDK's redacted wire dumps.
  These named loggers are left at their library default at all lower
  tiers — the SDK never lowers their level below it.

The handler is attached idempotently: subsequent calls do not stack
duplicates. Format is ``"%(message)s"`` (no logger name, no level
prefix), per slice conventions.
"""

from __future__ import annotations

import logging
import sys
import threading

from smartbroker_plus_sdk._sbp_log import resolve_sbp_log_tier
from smartbroker_plus_sdk._transport import _log_formatting

_HANDLER_NAME = "smartbroker_cli_stderr"
_PARENT_LOGGER = "smartbroker_plus_sdk"
_TRANSPORT_LOGGER = "smartbroker_plus_sdk._transport._http_transport"
_HTTPX_LOGGER = "httpx"
_HTTPCORE_LOGGER = "httpcore"
_auto_configure_lock = threading.Lock()


def apply_tier(tier: int) -> None:
    """Attach the stderr handler and set logger levels for ``tier``.

    Args:
        tier: Verbosity tier (1–3). Callers clamp out-of-range values
            before delegating here.
    """
    parent = logging.getLogger(_PARENT_LOGGER)
    stderr_handler = _attach_handler_once(parent)
    parent.setLevel(logging.INFO)
    logging.getLogger(_TRANSPORT_LOGGER).setLevel(logging.DEBUG)
    if tier >= 2:
        parent.setLevel(logging.DEBUG)
    if tier >= 3:
        _log_formatting.set_default_body_limit(None)
        _route_third_party_to(stderr_handler)


def _route_third_party_to(stderr_handler: logging.Handler) -> None:
    """Raise the ``httpx`` / ``httpcore`` loggers to ``DEBUG`` and route
    their records through the SDK stderr handler.

    Raising the level alone is not enough: those loggers are not
    descendants of ``smartbroker_plus_sdk``, so without a handler of
    their own their records fall through to ``logging.lastResort``
    (WARNING-only) and the operator sees nothing at ``-vvv``. Sharing the
    SDK handler instance gives them a path to stderr.
    """
    for name in (_HTTPX_LOGGER, _HTTPCORE_LOGGER):
        third_party = logging.getLogger(name)
        third_party.setLevel(logging.DEBUG)
        _attach_handler_once(third_party, stderr_handler)


def auto_configure_from_env() -> None:
    """Apply the ``SBP_LOG`` tier for library-mode consumers.

    Invoked from ``SmartbrokerClient`` / ``AsyncSmartbrokerClient``
    construction so library consumers get tiered logging purely by
    setting ``SBP_LOG`` — no helper to call. ``SBP_LOG`` is resolved
    once, at first configuration:

    * No-op when ``SBP_LOG`` is unset.
    * No-op when the SDK stderr handler is already attached — the CLI's
      ``-v`` path, or an earlier client, configured logging first and
      that resolution wins (CLI ``-v`` count beats ``SBP_LOG``).

    The check and the setup run under one lock, so clients constructed on
    several threads at once still configure logging once.

    Exits non-zero, via :func:`resolve_sbp_log_tier`, on an unknown
    ``SBP_LOG`` value.
    """
    with _auto_configure_lock:
        if _handler_attached(logging.getLogger(_PARENT_LOGGER)):
            return
        tier = resolve_sbp_log_tier()
        if tier < 1:
            return
        apply_tier(tier)


def _handler_attached(logger: logging.Logger) -> bool:
    return any(
        getattr(existing, "name", None) == _HANDLER_NAME for existing in logger.handlers
    )


def _attach_handler_once(
    logger: logging.Logger,
    shared_handler: logging.Handler | None = None,
) -> logging.Handler:
    """Attach the SDK stderr handler to ``logger`` at most once.

    Returns the handler bound to ``logger`` afterwards: the existing one
    when already present, otherwise ``shared_handler`` (or a freshly
    built stderr handler when ``shared_handler`` is ``None``). Passing an
    explicit handler lets the third-party loggers share the parent's
    instance.
    """
    for existing in logger.handlers:
        if getattr(existing, "name", None) == _HANDLER_NAME:
            return existing
    new_handler = shared_handler or _build_stderr_handler()
    logger.addHandler(new_handler)
    return new_handler


def _build_stderr_handler() -> logging.Handler:
    stream_handler = logging.StreamHandler(sys.stderr)
    stream_handler.name = _HANDLER_NAME
    stream_handler.setLevel(logging.DEBUG)
    stream_handler.setFormatter(logging.Formatter("%(message)s"))
    return stream_handler

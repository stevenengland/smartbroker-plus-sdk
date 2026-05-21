"""CLI and library logging configuration.

Three verbosity tiers:

* Tier 1 (``-v`` / ``SBP_LOG=info``): attach a stderr handler, lift the SDK
  parent logger (``smartbroker_plus_sdk``) to ``INFO`` so operator-meaningful
  events surface (2FA mint hint, user aborts, PKCE fallback), and put the
  existing concise transport logger
  (``smartbroker_plus_sdk._transport._http_transport``) at ``DEBUG``.
  Full wire dumps still require tier 2 — the ``_logging_transport`` logger
  inherits the parent's ``INFO`` level and is therefore quiet at this tier.
* Tier 2 (``-vv`` / ``SBP_LOG=debug``): set the SDK parent logger to
  ``DEBUG`` so all SDK loggers (including the new ``_logging_transport``)
  emit records, producing the full wire dump.
* Tier 3 (``-vvv`` / ``SBP_LOG=trace``): also set the module-level
  body-limit default to ``None`` (unlimited), and raise the third-party
  ``httpx`` and ``httpcore`` loggers to ``DEBUG`` so connection-pool and
  HTTP/2-frame events surface alongside the SDK's redacted wire dumps.
  These named loggers are left at their library default at all lower
  tiers — the SDK never lowers their level below it.

CLI ``-v`` count wins over ``SBP_LOG`` when both are set.  Four or more
``-v`` flags clamp silently to tier 3.

The handler is attached idempotently: subsequent calls do not stack
duplicates. Format is ``"%(message)s"`` (no logger name, no level
prefix), per slice conventions.
"""

from __future__ import annotations

import logging
import sys

from smartbroker_plus_sdk._sbp_log import resolve_sbp_log_tier
from smartbroker_plus_sdk._transport import _log_formatting

_HANDLER_NAME = "smartbroker_cli_stderr"
_PARENT_LOGGER = "smartbroker_plus_sdk"
_TRANSPORT_LOGGER = "smartbroker_plus_sdk._transport._http_transport"
_HTTPX_LOGGER = "httpx"
_HTTPCORE_LOGGER = "httpcore"


def configure_cli_logging(verbose: int) -> None:
    """Configure CLI logging based on verbosity level.

    CLI ``-v`` count wins over ``SBP_LOG``.  Counts above 3 clamp to 3.

    Args:
        verbose: Verbosity level (count of ``-v`` flags).  ``0`` means
            "no explicit flag" — ``SBP_LOG`` is consulted as a fallback.
    """
    env_tier = resolve_sbp_log_tier()
    effective = verbose if verbose > 0 else env_tier
    effective = min(effective, 3)
    if effective < 1:
        return
    _apply_tier(effective)


def configure_library_logging() -> None:
    """Configure SDK logging for library-mode consumers via ``SBP_LOG``.

    Reads the ``SBP_LOG`` environment variable and applies the matching
    verbosity tier using the same handler attachment and level mapping as
    the CLI's ``-v`` / ``-vv`` / ``-vvv`` paths.  No-op when ``SBP_LOG``
    is unset.
    """
    tier = resolve_sbp_log_tier()
    if tier < 1:
        return
    _apply_tier(tier)


def _apply_tier(tier: int) -> None:
    parent = logging.getLogger(_PARENT_LOGGER)
    _attach_handler_once(parent)
    parent.setLevel(logging.INFO)
    logging.getLogger(_TRANSPORT_LOGGER).setLevel(logging.DEBUG)
    if tier >= 2:
        parent.setLevel(logging.DEBUG)
    if tier >= 3:
        _log_formatting.set_default_body_limit(None)
        logging.getLogger(_HTTPX_LOGGER).setLevel(logging.DEBUG)
        logging.getLogger(_HTTPCORE_LOGGER).setLevel(logging.DEBUG)


def _attach_handler_once(parent: logging.Logger) -> None:
    for existing in parent.handlers:
        if getattr(existing, "name", None) == _HANDLER_NAME:
            return
    stream_handler = logging.StreamHandler(sys.stderr)
    stream_handler.name = _HANDLER_NAME
    stream_handler.setLevel(logging.DEBUG)
    stream_handler.setFormatter(logging.Formatter("%(message)s"))
    parent.addHandler(stream_handler)

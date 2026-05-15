"""CLI logging configuration.

Three verbosity tiers:

* ``-v`` (verbose >= 1): attach a stderr handler, lift the SDK parent
  logger (``smartbroker_plus_sdk``) to ``INFO`` so operator-meaningful
  events surface (2FA mint hint, user aborts, PKCE fallback), and put
  the existing concise transport logger
  (``smartbroker_plus_sdk._transport._http_transport``) at ``DEBUG``.
  Full wire dumps still require ``-vv`` — the ``_logging_transport``
  logger inherits the parent's ``INFO`` level and is therefore quiet
  at this tier.
* ``-vv`` (verbose >= 2): set the SDK parent logger to ``DEBUG`` so all
  SDK loggers (including the new ``_logging_transport``) emit records,
  producing the full wire dump.
* ``-vvv`` (verbose >= 3): also set the module-level body-limit default
  to ``None`` (unlimited).

The handler is attached idempotently: subsequent calls do not stack
duplicates. Format is ``"%(message)s"`` (no logger name, no level
prefix), per slice conventions.
"""

from __future__ import annotations

import logging
import sys

from smartbroker_plus_sdk._transport import _log_formatting

_HANDLER_NAME = "smartbroker_cli_stderr"
_PARENT_LOGGER = "smartbroker_plus_sdk"
_TRANSPORT_LOGGER = "smartbroker_plus_sdk._transport._http_transport"


def configure_cli_logging(verbose: int) -> None:
    """Configure CLI logging based on verbosity level.

    Args:
        verbose: Verbosity level (count of ``-v`` flags). ``0`` is
            silent; ``1`` enables concise transport logs; ``2`` enables
            full wire dumps; ``3`` additionally lifts the body-limit.
    """
    if verbose < 1:
        return
    parent = logging.getLogger(_PARENT_LOGGER)
    _attach_handler_once(parent)
    parent.setLevel(logging.INFO)
    logging.getLogger(_TRANSPORT_LOGGER).setLevel(logging.DEBUG)
    if verbose >= 2:
        parent.setLevel(logging.DEBUG)
    if verbose >= 3:
        _log_formatting.set_default_body_limit(None)


def _attach_handler_once(parent: logging.Logger) -> None:
    for existing in parent.handlers:
        if getattr(existing, "name", None) == _HANDLER_NAME:
            return
    stream_handler = logging.StreamHandler(sys.stderr)
    stream_handler.name = _HANDLER_NAME
    stream_handler.setLevel(logging.DEBUG)
    stream_handler.setFormatter(logging.Formatter("%(message)s"))
    parent.addHandler(stream_handler)

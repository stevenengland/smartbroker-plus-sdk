"""CLI logging configuration."""

import logging
import sys

_HANDLER_NAME = "smartbroker_cli_stderr"


def configure_cli_logging(verbose: int) -> None:
    """Configure CLI logging based on verbosity level.

    Args:
        verbose: Verbosity level. 0-1 = no handler, 2+ = stderr DEBUG handler.
    """
    sdk_logger = logging.getLogger("smartbroker_plus_api")
    for existing in sdk_logger.handlers:
        if getattr(existing, "name", None) == _HANDLER_NAME:
            return
    if verbose < 2:
        return
    log_handler = logging.StreamHandler(sys.stderr)
    log_handler.name = _HANDLER_NAME
    log_handler.setLevel(logging.DEBUG)
    log_handler.setFormatter(logging.Formatter("%(name)s %(levelname)s: %(message)s"))
    sdk_logger.addHandler(log_handler)
    sdk_logger.setLevel(logging.DEBUG)

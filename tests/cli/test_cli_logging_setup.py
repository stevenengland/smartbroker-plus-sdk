"""Unit tests for the _logging_setup helper module (not CLI-surface tests)."""

import logging

from smartbroker_plus_api._cli._logging_setup import (
    configure_cli_logging,
    _HANDLER_NAME,
)


def test_verbose_0_attaches_nothing() -> None:
    logger = logging.getLogger("smartbroker_plus_api")
    before = len(logger.handlers)
    configure_cli_logging(0)
    after = len(logger.handlers)
    assert after == before


def test_verbose_1_attaches_nothing() -> None:
    logger = logging.getLogger("smartbroker_plus_api")
    before = len(logger.handlers)
    configure_cli_logging(1)
    after = len(logger.handlers)
    assert after == before


def test_verbose_2_attaches_handler() -> None:
    logger = logging.getLogger("smartbroker_plus_api")
    for h in list(logger.handlers):
        if getattr(h, "name", None) == _HANDLER_NAME:
            logger.removeHandler(h)
    before = len(logger.handlers)
    configure_cli_logging(2)
    after = len(logger.handlers)
    assert after == before + 1
    for h in list(logger.handlers):
        if getattr(h, "name", None) == _HANDLER_NAME:
            logger.removeHandler(h)


def test_repeated_calls_no_duplicate() -> None:
    logger = logging.getLogger("smartbroker_plus_api")
    for h in list(logger.handlers):
        if getattr(h, "name", None) == _HANDLER_NAME:
            logger.removeHandler(h)
    configure_cli_logging(2)
    count1 = sum(
        1 for h in logger.handlers if getattr(h, "name", None) == _HANDLER_NAME
    )
    configure_cli_logging(2)
    count2 = sum(
        1 for h in logger.handlers if getattr(h, "name", None) == _HANDLER_NAME
    )
    assert count1 == 1
    assert count2 == 1
    for h in list(logger.handlers):
        if getattr(h, "name", None) == _HANDLER_NAME:
            logger.removeHandler(h)

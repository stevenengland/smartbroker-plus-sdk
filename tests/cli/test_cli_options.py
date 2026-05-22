"""Tests for the shared CLI option factories."""

from smartbroker_plus_sdk._cli._options import (
    account_option,
    exchange_option,
    page_size_option,
    portfolio_option,
)


def test_page_size_option_carries_canonical_flag_and_envvar() -> None:
    option = page_size_option()

    assert option.param_decls == ("--page-size",)
    assert option.envvar == "SMARTBROKER_PAGE_SIZE"


def test_account_option_carries_canonical_flag_and_envvar() -> None:
    option = account_option()

    assert option.param_decls == ("--account",)
    assert option.envvar == "SMARTBROKER_ACCOUNT"


def test_exchange_option_carries_canonical_flag_and_envvar() -> None:
    option = exchange_option()

    assert option.param_decls == ("--exchange",)
    assert option.envvar == "SMARTBROKER_EXCHANGE"


def test_portfolio_option_carries_canonical_flag_and_envvar() -> None:
    option = portfolio_option()

    assert option.param_decls == ("--portfolio",)
    assert option.envvar == "SMARTBROKER_PORTFOLIO"


def test_each_factory_returns_a_fresh_object_per_call() -> None:
    assert page_size_option() is not page_size_option()
    assert account_option() is not account_option()
    assert exchange_option() is not exchange_option()
    assert portfolio_option() is not portfolio_option()


def test_factories_honour_explicit_default_and_help() -> None:
    option = account_option(default="DE001", help="Custom account help.")

    assert option.default == "DE001"
    assert option.help == "Custom account help."


def test_page_size_option_defaults_to_twenty() -> None:
    assert page_size_option().default == 20

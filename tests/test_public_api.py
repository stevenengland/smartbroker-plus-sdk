import logging

import pytest

import smartbroker_plus_sdk

EXPECTED_SYMBOLS = frozenset(
    (
        # Clients
        "SmartbrokerClient",
        "AsyncSmartbrokerClient",
        "DEFAULT_TIMEOUT_SECONDS",
        # Auth helpers
        "CachedToken",
        "IssuerBinding",
        "FileTokenCache",
        "UnparsableRow",
        "ActiveCredential",
        "ActiveCredentialStore",
        "resolve_cache_dir",
        "OAuthClient",
        "AsyncOAuthClient",
        # Environment resolution
        "Environment",
        "AuthEndpoints",
        "resolve_environment",
        "resolve_custom_environment",
        # OAuth PKCE helpers
        "generate_code_verifier",
        "generate_code_challenge",
        "build_authorize_url",
        # Exceptions
        "SmartbrokerApiError",
        "AuthenticationError",
        "AuthorizationError",
        "NotFoundError",
        "ValidationError",
        "OrderRejectedError",
        "InsufficientBalanceError",
        "BuyingPowerExceededError",
        "InvalidLimitStepError",
        "StopLimitTooLowError",
        "MinimumInvestmentNotReachedError",
        "PennyStockLimitRequiredError",
        "NumbersNotAllowedError",
        "TurboCertificateNotAllowedError",
        "MinimumInvestmentExceedsBuyingPowerError",
        "PriceQueryFailedError",
        "ServerError",
        "SessionInvalidError",
        "SessionInvalidCause",
        "AuthorizationCodeRejectedError",
        "RetryExhaustedError",
        "NetworkError",
        "ResponseParseError",
        # Enums — common
        "OrderDirection",
        "OrderDirectionInput",
        "OrderModel",
        "ValidityType",
        "InstrumentType",
        "AssetQuotation",
        "ApiVersion",
        "OrderState",
        "StatusDetail",
        "TrailingStopType",
        "SortDirection",
        "OrderDirectionFilter",
        "OrderStateScope",
        # Enums — domain
        "PortfolioType",
        "RiskHint",
        "ModificationRequestStatus",
        "CostReportPositionType",
        "TransactionType",
        "TransactionState",
        "CancellationType",
        "TransactionSortField",
        "TransactionDateMode",
        # Models — common
        "ProblemDetail",
        "PaginatedResponse",
        # Models — auth
        "TokenResponse",
        # Models — orders
        "OrderRequest",
        "RealtimeOrderRequest",
        "Fee",
        "CalculatedOrder",
        "CalculationResponse",
        "CalculatedRealtimeOrder",
        "CalculationRealtimeResponse",
        "CalculatedOrderRequest",
        "CalculatedRealtimeOrderRequest",
        "Order",
        "Orders",
        "OrdersV2",
        # Models — modifications
        "ModificationValues",
        "ModificationCapabilities",
        "ModificationProperties",
        "ModificationCalculationRequest",
        "CalculatedModificationValues",
        "CalculatedModificationValuesResponse",
        "ModificationHistoryEntry",
        "ModificationHistory",
        "ModificationRequest",
        # Models — portfolios
        "RestAccount",
        "SecurityAccount",
        "CryptoAccount",
        "Portfolio",
        # Models — profile
        "CustomerProfileAccountNumbers",
        # Models — positions
        "Position",
        "Positions",
        # Models — exchange mapping
        "ExchangeMapping",
        "ExchangeMappingList",
        # Models — tradeability
        "AssetDetails",
        "Exchange",
        "TradeableExchanges",
        "Tradeability",
        "TURBOCERTIFICATE_NOT_ALLOWED",
        # Paging
        "Paging",
        # Filters
        "OrderListFilters",
        "PositionListFilters",
        "AccountTransactionListFilters",
        "AccountTransactionV2ListFilters",
        # Models — cost report
        "CostReport",
        "CostReportOrderData",
        "CostReportPosition",
        # Models — account transactions
        "AccountTransactions",
        "RestAccountTransaction",
        "AccountTransactionsV2",
        "AccountTransactionV2",
        "AccountDetailsV2",
        "SecurityDetailsV2",
        "DeviseDetailsV2",
        "AdditionalInformationV2",
        # Models — marketstate
        "Marketstate",
        "QuoteData",
        "CloseData",
    )
)


def test_order_state_scope_re_exported_at_public_top_level() -> None:
    import smartbroker_plus_sdk as sdk

    assert sdk.OrderStateScope is not None
    assert "OrderStateScope" in sdk.__all__


def test_environment_resolvers_importable_from_package_root() -> None:
    from smartbroker_plus_sdk import (
        AuthEndpoints,
        Environment,
        resolve_custom_environment,
        resolve_environment,
    )

    imported = {
        "Environment": Environment,
        "AuthEndpoints": AuthEndpoints,
        "resolve_environment": resolve_environment,
        "resolve_custom_environment": resolve_custom_environment,
    }

    assert imported == {
        name: getattr(smartbroker_plus_sdk, name)
        for name in smartbroker_plus_sdk.__all__
        if name in imported
    }


def test_prod_environment_exposes_its_registered_loopback_redirect_uri() -> None:
    from smartbroker_plus_sdk import Environment, resolve_environment

    endpoints = resolve_environment(Environment.PROD)

    assert endpoints.default_redirect_uri == "http://127.0.0.1:9442/reachme"


def test_sand_environment_exposes_its_registered_loopback_redirect_uri() -> None:
    from smartbroker_plus_sdk import Environment, resolve_environment

    endpoints = resolve_environment(Environment.SAND)

    assert endpoints.default_redirect_uri == "http://127.0.0.1:8765/callback"


def test_custom_environment_resolver_accepts_a_caller_supplied_realm_base() -> None:
    from smartbroker_plus_sdk import resolve_custom_environment

    endpoints = resolve_custom_environment("https://sso.example.com/realms/myapp")

    assert endpoints.token_url == (
        "https://sso.example.com/realms/myapp/protocol/openid-connect/token"
    )


def test_all_exports_expected_symbols() -> None:
    assert set(smartbroker_plus_sdk.__all__) == EXPECTED_SYMBOLS


@pytest.mark.parametrize("symbol", sorted(EXPECTED_SYMBOLS))
def test_exported_symbol_resolves(symbol: str) -> None:
    assert getattr(smartbroker_plus_sdk, symbol) is not None


def test_no_accidental_exports() -> None:
    import types

    public_names = {
        name
        for name in dir(smartbroker_plus_sdk)
        if not name.startswith("_")
        and not isinstance(getattr(smartbroker_plus_sdk, name), types.ModuleType)
    }
    assert public_names == EXPECTED_SYMBOLS


def test_named_logger() -> None:
    pkg_logger = logging.getLogger("smartbroker_plus_sdk")
    assert len(pkg_logger.handlers) == 1
    assert isinstance(pkg_logger.handlers[0], logging.NullHandler)


@pytest.mark.parametrize(
    "exc_name",
    [
        "SmartbrokerApiError",
        "AuthenticationError",
        "AuthorizationError",
        "NotFoundError",
        "ValidationError",
        "OrderRejectedError",
        "InsufficientBalanceError",
        "BuyingPowerExceededError",
        "PriceQueryFailedError",
        "ServerError",
        "RetryExhaustedError",
        "TurboCertificateNotAllowedError",
        "MinimumInvestmentExceedsBuyingPowerError",
        "AuthorizationCodeRejectedError",
        "NetworkError",
        "ResponseParseError",
    ],
)
def test_exception_importable_from_public_module(exc_name: str) -> None:
    import importlib

    mod = importlib.import_module("smartbroker_plus_sdk.exceptions")
    assert hasattr(mod, exc_name)


def test_exceptions_module_all_matches_expected() -> None:
    import importlib

    mod = importlib.import_module("smartbroker_plus_sdk.exceptions")
    expected = frozenset(
        [
            "SmartbrokerApiError",
            "AuthenticationError",
            "AuthorizationError",
            "NotFoundError",
            "ValidationError",
            "OrderRejectedError",
            "InsufficientBalanceError",
            "BuyingPowerExceededError",
            "PriceQueryFailedError",
            "ServerError",
            "SessionInvalidError",
            "SessionInvalidCause",
            "AuthorizationCodeRejectedError",
            "RetryExhaustedError",
            "InvalidLimitStepError",
            "StopLimitTooLowError",
            "MinimumInvestmentNotReachedError",
            "PennyStockLimitRequiredError",
            "NumbersNotAllowedError",
            "TurboCertificateNotAllowedError",
            "MinimumInvestmentExceedsBuyingPowerError",
            "NetworkError",
            "ResponseParseError",
        ]
    )
    assert frozenset(mod.__all__) == expected


def test_root_exposes_the_same_exception_surface_as_the_exceptions_module() -> None:
    # given
    from smartbroker_plus_sdk import exceptions

    def is_exception_surface(value: object) -> bool:
        return value is exceptions.SessionInvalidCause or (
            isinstance(value, type) and issubclass(value, BaseException)
        )

    # when
    root_surface = {
        name
        for name in smartbroker_plus_sdk.__all__
        if is_exception_surface(getattr(smartbroker_plus_sdk, name))
    }

    # then
    assert root_surface == set(exceptions.__all__)


def test_py_typed_marker_present() -> None:
    import importlib.resources

    ref = importlib.resources.files("smartbroker_plus_sdk").joinpath("py.typed")
    assert ref.is_file()


def test_package_exposes_no_version_symbol() -> None:
    assert not hasattr(smartbroker_plus_sdk, "__version__")

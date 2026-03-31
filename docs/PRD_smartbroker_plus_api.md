# PRD: smartbroker-plus-api — Python SDK for Smartbroker+ B2B API

## Problem Statement

The Smartbroker+ B2B API provides 35+ REST endpoints across three services (B2B trading API, Token Service, Transaction Service) for integrating securities trading into third-party applications. There is currently no Python SDK to consume these APIs. Developers who want to interact with the Smartbroker+ platform from Python must manually handle HTTP requests, OAuth2 Authorization Code + PKCE authentication, 2FA token lifecycle management, response parsing, retry logic, and error handling. This is error-prone, insecure if done ad-hoc, and duplicates effort across consumers.

## Solution

Build **smartbroker-plus-api** — a Python SDK published on PyPI that provides a clean, typed, secure, and reliable interface to the complete Smartbroker+ B2B API. The SDK will:

- Expose both synchronous and asynchronous clients
- Use Pydantic v2 models for all request/response types, providing full IDE autocompletion and runtime validation
- Manage OAuth2 token lifecycle (exchange authorization code → access/refresh tokens, auto-refresh)
- Handle the full 2FA token flow (create → poll until APPROVED → inject header) transparently for mutating operations
- Implement built-in retry with configurable exponential backoff for transient failures
- Surface errors through a custom exception hierarchy
- Accept all secrets (API key, OAuth credentials) exclusively via constructor parameters — never read from environment variables

## User Stories

1. As a Python developer, I want to install the SDK via `pip install smartbroker-plus-api`, so that I can integrate Smartbroker+ trading into my application without reimplementing HTTP/auth plumbing.
2. As a Python developer, I want typed request and response models, so that my IDE provides autocompletion and my code catches type errors before runtime.
3. As a Python developer, I want to instantiate a client with my API key and OAuth credentials, so that I can start making authenticated API calls immediately after exchanging the authorization code.
4. As a Python developer, I want the SDK to auto-refresh expired OAuth access tokens using the refresh token, so that long-running sessions don't break.
5. As a Python developer, I want the SDK to handle the 2FA token flow transparently when I create, modify, or cancel orders, so that I don't have to manually create tokens, poll their status, and inject headers.
6. As a Python developer, I want to list my portfolios, so that I can discover portfolio IDs needed for all subsequent trading operations.
7. As a Python developer, I want to check the tradeability of an ETF by ISIN, so that I can discover available exchanges, order models (MARKET, LIMIT, etc.), and validity types before placing an order.
8. As a Python developer, I want to calculate a basic order (MARKET or LIMIT) for an ETF, so that I can preview fees, trade amount, and buying power impact before committing.
9. As a Python developer, I want to create a basic order (BUY or SELL) for an ETF using the calculated order data, so that I can execute trades programmatically.
10. As a Python developer, I want to list my positions, so that I can see my current holdings and decide what and how much to sell.
11. As a Python developer, I want to list open, executed, and all orders, so that I can monitor my trading activity.
12. As a Python developer, I want to retrieve details of a specific order by order number, so that I can check its status and execution details.
13. As a Python developer, I want to cancel an open order, so that I can abort trades that are no longer desired.
14. As a Python developer, I want to use an async client (`AsyncSmartbrokerClient`), so that I can integrate the SDK into async applications (FastAPI, aiohttp, etc.).
15. As a Python developer, I want to use a sync client (`SmartbrokerClient`), so that I can use the SDK in simple scripts and synchronous applications.
16. As a Python developer, I want clear, specific exceptions (e.g., `AuthenticationError`, `InsufficientBalanceError`, `OrderRejectedError`), so that I can handle different failure modes appropriately.
17. As a Python developer, I want built-in retry for transient HTTP failures (5xx, timeouts), so that my application is resilient without me implementing retry logic.
18. As a Python developer, I want to calculate and create realtime orders, so that I can execute trades at live market prices with instant execution.
19. As a Python developer, I want to modify open orders (change limit, model, validity), so that I can adjust orders without cancelling and recreating them.
20. As a Python developer, I want to retrieve order modification properties, so that I can discover which fields are modifiable for a given order.
21. As a Python developer, I want to retrieve order modification history, so that I can audit changes made to an order.
22. As a Python developer, I want to retrieve cost reports for an order calculation, so that I can display ex-ante cost information to end users.
23. As a Python developer, I want to list account transactions, so that I can view the full history of debits and credits.
24. As a Python developer, I want to get market state/crypto prices by ISIN, so that I can display current pricing information.
25. As a Python developer, I want to fetch account numbers for the current profile, so that I can identify specific accounts for account-scoped operations.
26. As a Python developer, I want to check service health, so that I can verify connectivity before performing operations.
27. As a Python developer, I want to list orders and positions for a specific account (not just the default), so that I can work with crypto accounts and side portfolios.
28. As a Python developer, I want to use V2 order listing endpoints that include partial execution summaries, so that I get richer order data in a single call.
29. As a Python developer, I want to configure the base URL at client construction, so that I can target sandbox, QA, or production environments.
30. As a Python developer, I want the SDK to log diagnostic information using Python's stdlib `logging` module, so that I can troubleshoot issues using my application's existing logging configuration.
31. As a Python developer, I want to explicitly manage 2FA tokens (create, poll, refresh, invalidate) when I need fine-grained control, so that I can integrate with custom approval workflows while still having the transparent flow available.
32. As a Python developer, I want to place advanced order types (Trailing Stop Loss, One-Cancels-the-Other, Stop Market, Stop Limit), so that I can implement sophisticated trading strategies.

## Implementation Decisions

### Architecture

- **Layered Architecture** with four layers: Transport → Auth → Resources → Models
- This is a **pure API wrapping SDK** with no business logic beyond auth lifecycle and retry
- No Hexagonal/Clean Architecture overhead — the SDK's "port" is the vendor HTTP API, which is fixed and external

### Module Design

The SDK is organized into deep modules that group related functionality behind simple interfaces:

- **`client`** — `SmartbrokerClient` (sync) and `AsyncSmartbrokerClient` (async). Entry point for all API operations. Owns resource instances. Constructed with `base_url`, `api_key`, `client_id`, and optional `client_secret`.
- **`auth/oauth`** — Manages the OAuth2 Authorization Code + PKCE flow. Handles: exchange authorization code for tokens, auto-refresh expired access tokens, logout. The initial browser redirect for user login is the consumer's responsibility — the SDK picks up from the authorization code onwards.
- **`auth/two_factor`** — Manages the full 2FA token lifecycle: create token → poll status until APPROVED (with configurable timeout and interval) → return approved token ID. Also exposes building blocks (`create_token`, `get_token_status`, `refresh_token`, `invalidate_token`) for consumers who need manual control.
- **`transport/http_client`** — Thin wrapper around `httpx.Client` / `httpx.AsyncClient`. Responsibilities: inject `Authorization` and `X-API-KEY` headers, deserialize responses into Pydantic models, translate HTTP errors to SDK exceptions. Does not contain retry logic.
- **`transport/retry`** — Configurable retry policy with exponential backoff. Applied to transient failures (HTTP 5xx, connection errors, timeouts). Configurable max retries, base delay, and max delay.
- **`resources/*`** — One module per API tag. Each resource class takes the transport client as a dependency and exposes methods matching the vendor's `operationId` in snake_case. Example: `orders.calculate_order(portfolio_id, request)`, `portfolios.get_portfolios()`.
- **`models/*`** — Pydantic v2 models grouped by domain. Shared enums (OrderDirection, OrderModel, ValidityType, InstrumentType, etc.) live in `models/common`. Each domain file contains all related request/response models.
- **`exceptions`** — Hierarchy rooted at `SmartbrokerApiError`. Branches: `AuthenticationError` (401), `AuthorizationError` (403), `NotFoundError` (404), `ValidationError` (400/412), `OrderRejectedError`, `InsufficientBalanceError`, `BuyingPowerExceededError`, `ServerError` (5xx), `TwoFactorError` (2FA flow failures), `RetryExhaustedError`.

### Key Technical Decisions

1. **HTTP client:** `httpx` — supports both sync and async from one library
2. **Data models:** Pydantic v2 — validation, serialization, IDE support
3. **Secrets handling:** All credentials (API key, client_id, client_secret, authorization codes, tokens) passed via constructor/method parameters only. The SDK never reads environment variables, config files, or any external source.
4. **Sync + async duality:** Both clients share the same resource/model layer. The transport layer provides sync (`httpx.Client`) and async (`httpx.AsyncClient`) variants. Resource classes are parameterized by the transport type.
5. **Base URL:** No default. Consumer must provide explicitly at client construction. This prevents accidental production calls during development.
6. **API naming:** Methods follow snake_case versions of the vendor's `operationId` values. Resource grouping follows the API's tag structure (Orders, Portfolios, Positions, Tradeability, etc.).
7. **2FA integration:** For order creation, modification, and cancellation, the SDK transparently handles the 2FA flow. The consumer can opt out and manage tokens manually if needed.
8. **Error mapping:** The vendor returns RFC 9457 ProblemDetail responses. The SDK maps known `messageKey` values (ORDER_REJECTED, INSUFFICIENT_BALANCE, BUYINGPOWER_EXCEEDED, etc.) to specific exception subclasses. Unknown errors map to the generic `ValidationError`.
9. **Pagination:** Order listing and position endpoints support pagination. The SDK exposes `page_offset` and `page_size` parameters. No automatic pagination/iteration — the consumer controls paging.
10. **Project rename:** The project will be renamed from `my-project` / `my_project` to `smartbroker-plus-api` / `smartbroker_plus_api` as the first implementation step.

### Runtime Dependencies

- `httpx` — HTTP client (sync + async)
- `pydantic>=2.0` — data models and validation

No other runtime dependencies. The SDK intentionally keeps its dependency footprint minimal.

## Testing Decisions

### What Makes a Good Test

- Tests verify **external behavior** (inputs → outputs, side effects), not implementation details
- Tests should survive refactoring of internals without modification
- Each test has a single reason to fail
- Test names describe the scenario and expected outcome

### Modules Under Test

**All modules will have tests.** Specific strategies:

| Module | Test Strategy |
|---|---|
| `transport/http_client` | Mock httpx responses. Verify header injection, deserialization, error mapping. |
| `transport/retry` | Test retry behavior with simulated failures. Verify backoff timing, max retries, which errors trigger retry. |
| `auth/oauth` | Mock token endpoint responses. Test code exchange, token refresh, expired token handling. |
| `auth/two_factor` | Mock token service responses. Test create→poll→approve flow, timeout handling, error cases. |
| `resources/*` | Mock transport layer. Verify correct URL construction, parameter passing, response model deserialization for each endpoint. |
| `models/*` | Test Pydantic model validation: required fields, enum validation, serialization/deserialization round-trips. |
| `exceptions` | Test exception hierarchy, error mapping from ProblemDetail responses. |
| `client` | Integration-style tests verifying the full client wires resources correctly. |

### E2E Tests

- Use **WireMock** via **testcontainers** to simulate the vendor API
- E2E tests verify the full request/response cycle including auth, headers, serialization, and error handling
- Run with `python ./tools/tests.py --short --e2e`

### Testing Tools

- **mockito** for mocking (per project convention — not unittest.mock)
- **testcontainers** + **wiremock** for E2E tests
- **pytest** as test runner with existing fixtures (`when`, `unstub` from conftest.py)

## Roadmap

### Priority 1 — Auth + ETF Buy/Sell (Market & Limit Orders)

This phase delivers the minimum viable SDK for the core use case: authenticate, discover portfolios, check tradeability, calculate and place Market and Limit orders for ETFs, view positions and orders, and cancel orders.

| Step | Module | Description |
|---|---|---|
| **1.1** | Project | Rename `my-project` → `smartbroker-plus-api`, update all references |
| **1.2** | `models/common` | Shared enums (OrderDirection, OrderModel, ValidityType, InstrumentType, AssetQuotation, OrderState, TrailingStopType, SortDirection), ProblemDetail model, pagination types |
| **1.3** | `exceptions` | Full exception hierarchy: SmartbrokerApiError → AuthenticationError, AuthorizationError, NotFoundError, ValidationError, OrderRejectedError, InsufficientBalanceError, BuyingPowerExceededError, ServerError, TwoFactorError, RetryExhaustedError |
| **1.4** | `transport/retry` | Retry policy with configurable exponential backoff |
| **1.5** | `transport/http_client` | httpx wrapper with auth header injection, response deserialization, error-to-exception mapping |
| **1.6** | `models/auth` | Token, ApprovalRequiredError, Transaction, TransactionStatus models |
| **1.7** | `auth/oauth` | OAuth2 Authorization Code + PKCE: exchange code for tokens, refresh tokens, logout |
| **1.8** | `auth/two_factor` | Full 2FA flow: create_token → poll_until_approved → return token ID. Plus manual building blocks. |
| **1.9** | `models/portfolios` | Portfolio, RestAccount, SecurityAccount, CryptoAccount models |
| **1.10** | `resources/portfolios` | `get_portfolios()` — list all customer portfolios |
| **1.11** | `models/tradeability` | Tradeability, TradeableExchanges, Exchange, AssetDetails models |
| **1.12** | `resources/tradeability` | `check_tradeability(portfolio_id, isin)`, `check_tradeability_with_account(...)`, `check_tradeability_v1(...)` |
| **1.13** | `models/orders` | Order, Orders, OrderRequest, CalculatedOrder, CalculatedOrderRequest, CalculationResponse, Fee models |
| **1.14** | `resources/orders` | `calculate_order(...)`, `create_basic_order(...)` (with transparent 2FA), `get_order(...)`, `get_open_orders(...)`, `get_executed_orders(...)`, `get_open_and_executed_orders(...)`, `cancel_order(...)` (with transparent 2FA) |
| **1.15** | `models/positions` | Position, Positions models |
| **1.16** | `resources/positions` | `get_positions(portfolio_id)`, `get_positions_for_account(...)` |
| **1.17** | `client` | `SmartbrokerClient` (sync) and `AsyncSmartbrokerClient` (async) entry points wiring everything together |
| **1.18** | `__init__` | Public API exports, package metadata |

### Priority 2 — Complete API Coverage

This phase adds all remaining endpoints for full vendor API coverage.

| Step | Module | Description |
|---|---|---|
| **2.1** | `models/orders` | RealtimeOrderRequest, CalculatedRealtimeOrder, CalculatedRealtimeOrderRequest, CalculationRealtimeResponse models |
| **2.2** | `resources/orders` | `calculate_realtime_order(...)`, `create_realtime_order(...)` (with transparent 2FA) |
| **2.3** | `resources/orders` | Account-scoped order endpoints: `get_order_for_account(...)`, `get_open_orders_for_account(...)`, `get_executed_orders_for_account(...)`, `get_open_and_executed_orders_for_account(...)` |
| **2.4** | `resources/orders_v2` | V2 order listing: `get_open_orders(...)`, `get_executed_orders(...)`, `get_open_and_executed_orders(...)` — with partial execution summaries |
| **2.5** | `models/modifications` | RestOrderModificationRequest, RestOrderModificationValues, OrderModificationCalculationRequest, OrderCalculatedModificationValues, OrderCalculatedModificationValuesResponse, RestOrderModificationHistory, RestOrderModificationHistoryRequest, RestOrderModificationCapabilities, RestOrderModificationProperties models |
| **2.6** | `resources/order_modifications` | `get_modification_properties(...)`, `calculate_modification(...)`, `modify_order(...)` (with transparent 2FA), `get_modification_history(...)` |
| **2.7** | `models/cost_report` | Costreport, CostreportOrderData, CostreportPosition models |
| **2.8** | `resources/cost_report` | `get_cost_estimation(portfolio_id, exante_request_id)` |
| **2.9** | `models/account_transactions` | AccountTransactions, RestAccountTransaction models |
| **2.10** | `resources/account_transactions` | `get_account_transactions(portfolio_id, account_number)` |
| **2.11** | `models/marketstate` | Marketstate, QuoteData, CloseData models |
| **2.12** | `resources/marketstate` | `get_crypto_prices(isin)` |
| **2.13** | `resources/profile` | `get_account_numbers()` — fetch profile account numbers |
| **2.14** | `resources/health` | `get_health()` — service health check |
| **2.15** | Release | PyPI packaging, README, usage documentation |

## Out of Scope

- **User login UI/browser integration** — The SDK does not implement the OAuth2 browser redirect flow. The consumer is responsible for presenting the Keycloak login page and capturing the authorization code.
- **Exchange mapping service** — The separate `/trading/api/v1/exchangeMappingList` endpoint is not part of the B2B API scope. Consumers can call it independently.
- **Portfolio analytics / trading strategies** — The SDK is a pure API wrapper with no business logic.
- **Persistent token storage** — Tokens are held in memory for the client's lifetime. The consumer manages persistence across sessions if needed.
- **Rate limiting** — The vendor API docs do not specify rate limits. The SDK does not implement client-side rate limiting.
- **WebSocket / streaming** — The vendor API is REST-only; no streaming endpoints are documented.
- **Savings plans / withdrawal plans** — While the order direction enum includes `BUY_SAVINGSPLAN` and `SELL_WITHDRAWALPLAN`, no dedicated savings plan endpoints are in the vendor API spec.

## Further Notes

- The vendor API is in **beta phase** — contracts are required for live environment access. The SDK should be designed to adapt to API changes with minimal breaking changes to consumers.
- **PKCE is mandatory** for B2C customers with local applications (RFC 8252 §8.1). The SDK's OAuth module must implement PKCE code challenge/verifier generation.
- The vendor uses **German-language error messages** in some ProblemDetail responses (e.g., "Kontostand nicht ausreichend"). The SDK should map errors by `messageKey`, not by human-readable text.
- **Crypto orders** require special handling: `accountNumber` must be the crypto account number from the portfolios call, and `custodyCountry` must be `DE_CRYPTO`. The SDK models should validate this.
- **Partial executions** in order responses can result in multiple Order objects for a single order number. The V2 endpoints provide `partialExecutionSummaries` as a separate map.
- The **2FA token has an expiration time** (`exp` field). The SDK's polling flow should respect this and raise `TwoFactorError` if the token expires before approval.
- **Stdlib logging** should be used with a named logger (`logging.getLogger("smartbroker_plus_api")`) following Python library conventions. No log output by default — consumers configure handlers.

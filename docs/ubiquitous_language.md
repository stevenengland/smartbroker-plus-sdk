# Ubiquitous Language

Domain glossary for the Smartbroker+ B2B SDK.

> **Triage rule:** when SDK and vendor docs disagree on a name, the vendor
> wins. Sources: the vendor's B2B API documentation and the b2b swagger spec
> (before 1.0 also the retired token-service and transaction-service specs).
> Vendor material is not distributed with this repository; see
> [`docs/development.md`](development.md) for how to hydrate it.
> Sub-namespaces map to [`docs/architecture.md`](architecture.md).

## Identity & access

| Term              | Definition                                                                                                          |
| ----------------- | ------------------------------------------------------------------------------------------------------------------- |
| **Partner**       | A B2B integrator onboarded with an OAuth2 `client_id` (and `client_secret`); consumes the SDK on behalf of customers. |
| **Customer**      | The end user holding accounts and portfolios at Smartbroker+.                                                       |
| **Access token**  | Short-lived OAuth2 bearer (Authorization Code + PKCE).                                                              |
| **Refresh token** | OAuth2 credential that mints a new access token without re-login.                                                   |
| **Bearer token**  | OAuth2 access token from Keycloak; synonym for **Access token** in prose. Use *bearer token* where the transport's `Authorization: Bearer` header is meant. |
| **Session**       | One login: the server-side state an Authorization Code + PKCE login opens in the browser, and the **Refresh token** that carries it. It authorises every call, orders included. It ends at its **Session expiry**, or earlier when a logout ends it on the server; `sbplus auth logout` sends one only for a login that carries its **Issuer binding**. A second login while the browser session is still open joins that session rather than starting a new one. |
| **Session expiry** | The fixed instant a **Session** ends: 30 days after the login that opened it. Refreshing does not move it. The token endpoint reports the time left as `refresh_expires_in`; the SDK stores it as `refresh_expires_at` (Unix epoch seconds, `None` when unknown) and warns in the last seven days. Once passed, a refresh raises `SessionInvalidError` and the CLI exits 11. |
| **Login approval** | The second factor inside the login: after the credentials, Smartbroker+ asks the **Customer** to approve the login in its app (bound once by SMS). Part of the OAuth flow, not a token the SDK handles. |
| **Safety margin** | Preemptive-refresh threshold for the **Access token**: 60 s. A token within its safety margin is refreshed before the next request, for every resource. |
| **Credential**    | A `(base_url, client_id, alias?)` triple plus its persisted OAuth tokens. The CLI's first-class auth-layer concept; never refer to it as an *account* (that term is reserved for the trading-account semantic below). |
| **Issuer binding** | The authorization server a cached token pair was issued by, stored in the same token row as the pair (`CachedToken.issuer`, with the named `environment` and the `alias`; an application passes it to `CachedToken.from_token_response` as an `IssuerBinding`). A row carrying it is written as schema v4; a row without it stays the v3 row earlier releases read. The CLI sends a cached pair and its client secret only there; a row without one needs a fresh login. |
| **Alias**         | The user-facing identifier of a **Credential**. Lowercase ASCII, `[a-z0-9._-]{1,32}`. Displayed by `sbplus auth list` and accepted as the positional argument by `auth use` / `refresh` / `status` / `logout`. |
| **Reserved alias** | A short canonical name (`sand`, `prod`) tied to a canonical base URL via `RESERVED_BASE_URLS`. Reserved aliases cannot be claimed by custom-URL logins. New environments (`qa`, `test`, …) are added by extending `ReservedCredential` + the map. |

What an operator does about a **Session** — seeing its end, the warning, the
recovery — is in [`session_lifetime.md`](session_lifetime.md).

Avoid: *user* (use **Customer**), *bearer/JWT/MFA/OTP* (use the precise term),
*session token* (the OAuth pair already covers it), *auth account* / *login
account* (use **Credential**; *account* is the trading concept below), *2FA*
for the second factor (use **Login approval**).

## Portfolios & accounts

Cross-ref: `smartbroker_plus_sdk.account`.

| Term                 | Definition                                                                                                       |
| -------------------- | ---------------------------------------------------------------------------------------------------------------- |
| **Portfolio**        | A customer's container of accounts. Typed `TRADING` (orders allowed) or `INTEREST` (`Zinskonto`, no orders).     |
| **Cash account**     | Settlement account holding fiat, with `iban`, `balance`, `buyingPower`.                                          |
| **Security account** | Account holding non-crypto securities.                                                                           |
| **Crypto account**   | Account holding crypto positions; orders against it require `custodyCountry: DE_CRYPTO`.                         |
| **Buying power**     | Funds usable for new orders. Exists at portfolio (`totalBuyingPower`) and account level.                         |
| **Position**         | A current holding of one instrument within one account; carries units, prices, P&L.                              |

Avoid: *depot* (vendor's `depotNumber` is a low-level identifier, not the
domain term), *holding/lot* (use **Position**), *wallet* (use **Crypto account**).

## Instruments & market data

Cross-ref: `smartbroker_plus_sdk.market`, `smartbroker_plus_sdk.trading`.

| Term                | Definition                                                                                                        |
| ------------------- | ----------------------------------------------------------------------------------------------------------------- |
| **Instrument**      | A tradeable financial object identified by **ISIN**.                                                              |
| **Instrument type** | `SHARE`, `BOND`, `STOCKRIGHT`, `PARTICIPATIONCERTIFICATE`, `INVESTMENTFUND`, `WARRANT`, `CERTIFICATE`, `CRYPTO`.   |
| **Asset quotation** | How a price is expressed: `UNIT`, `PERCENTAGE`, `BASE_POINT`.                                                     |
| **Exchange**        | Trading venue identified by short code (e.g. `NAD`); B2B uses `coperitusNaming` codes.                            |
| **Tradeability**    | Whether a customer is *permitted* to buy/sell a given instrument on a given exchange, with reasons and risk hints. A permission answer, not a market-state one — see *Flagged ambiguities*. |
| **Market state**    | Live and previous-close pricing snapshot (bid, ask, close).                                                       |

**Trade currency** is the instrument's quote currency; **payment currency**
is the settlement currency. They are not synonyms.

**Custody country** identifies where the instrument is held; required on
`SELL`. Crypto uses the sentinel `DE_CRYPTO`.

Avoid: *symbol/ticker/WKN* for **ISIN**, *market/venue* for **Exchange**,
*asset/security* without context (use **Instrument**), *quote currency* (use
**Trade currency**), *settlement currency* (use **Payment currency**).

## Order lifecycle

Cross-ref: `smartbroker_plus_sdk.trading`.

An **Order** is a customer's instruction to trade an instrument. Lifecycle:
**Calculate** → **Create** → state transitions
(`OPEN` → `EXECUTED` | `CANCELLED`).

| Term                | Definition                                                                                                              |
| ------------------- | ----------------------------------------------------------------------------------------------------------------------- |
| **Order direction** | `BUY` or `SELL`.                                                                                                        |
| **Order model**     | The *kind* of order: `MARKET`, `LIMIT`, `STOP_MARKET`, `STOP_LIMIT`, `TRAILING_STOP_LOSS`, `ONE_CANCELS_THE_OTHER` (OCO). |
| **Validity type**   | `GOOD_FOR_THE_DAY`, `GOOD_THIS_MONTH(_PLUS_ONE)`, `GOOD_TILL_CANCELLED`, `GOOD_FOR_DATE`, and `UNDEFINED` (see `docs/api_official/documentation_issues.md`). |
| **Calculate**       | Pre-flight pricing (basic or realtime) returning calculated order data + fees. Required before create.                  |
| **Create**          | Submission of an order using the calculated payload. Authorised by the **Session**.                                      |
| **Exante request ID** | Server correlation ID (`exanteRequestid`) tying a calculation to its create or modify follow-up.                      |
| **Order listing**   | `list()` returns one of two models by requested capability: **`Orders`** (V1, plain entries) or **`OrdersV2`** (V2, entries plus `partial_execution_summaries`). Asking for partial-execution data implies V2; callers never pass a version. |

**Units** is the canonical name for the traded quantity (per swagger). The
vendor sometimes serializes the same value as `numbers` on calculated
payloads — same quantity, two field names.

Per the **Order model**, additional fields apply: `limit` (LIMIT, OCO),
`stopLimit` (STOP_LIMIT, TSL, OCO), `trailingStop` + `trailingStopType`
(`ABSOLUTE` | `PERCENTAGE`) for TSL.

Avoid: *trade/transaction* for **Order**, *order type/order kind* (use
**Order model**), *side* (use **Order direction**), *TIF/time-in-force* (use
**Validity type**), *quote/simulate* for **Calculate**, *quantity/size* for
**Units**.

## Order modification

Cross-ref: `smartbroker_plus_sdk.trading`.

A modification follows: **Get modification properties** (lists changeable
fields and allowed values) → **Calculate modification** (yields a fresh
**exante request ID**) → **Modify**. The fresh exante
ID matters: reusing the original create's ID will be rejected.

A **Modification history** records past modification requests on an order,
each with its own status (`ACTIVE`, `OPEN`, `CANCELLED`, `PROCESSED`,
`REFUSED`, …).

## Costs & transactions

A **Cost report** is a MiFID-style cost disclosure (entry, running, exit,
FX cost lines) attached to an order calculation. Itemised charges within
calculated orders are **fees**.

An **Account transaction** is a booking on a cash account, typed by
`TransactionType` and dated by booking date (recorded) and value date
(value-effective for interest/balance).

## Errors

Vendor errors follow RFC 9457 problem-details (`type`, `title`, `status`,
`detail`, `instance`). Where a machine-readable code is supplied it lives in
`properties.messageKey` (`ORDER_REJECTED`, `BUYINGPOWER_EXCEEDED`,
`INSUFFICIENT_BALANCE`, …) and selects a typed member of the public
`SmartbrokerApiError` hierarchy. It is not guaranteed to be there: a refusal
carrying no code surfaces as the parent class for its status, with the problem
detail attached — see *Flagged ambiguities*. Every exception in the hierarchy
carries the code as `message_key`, `None` for a keyless refusal, so a caller
reads the refusal's identity without reaching into the problem body. `httpx`
and stdlib exceptions must never leak past the public surface.

The **wire status** is the HTTP status of the response an exception was built
from. Every member of the hierarchy exposes it as `status_code`, `None` when
no response produced the exception. It is distinct from the `status` field a
problem document carries — see *Flagged ambiguities*.

An error response of the API is a **genuine problem document** when the SDK
could parse it as one and it arrived as `application/problem+json`. Any other
error response of the API leaves two facts on the exception. So does every
error response of the login server, `application/problem+json` included, because
the SDK reads no problem document from it. The **response
content type**, `response_content_type`, is its media type without parameters.
The **response excerpt**, `response_excerpt`, is one bounded line about the body
that shows only values known to be safe. It is text for logs, not data. See
[`fail-closed-error-excerpt-over-body-masking.md`](decisions/fail-closed-error-excerpt-over-body-masking.md).

The **final attempt** is the last request the SDK sends for a retried call
before it gives up. Its error is exposed as `last_error` on
`RetryExhaustedError`, and it is the only attempt whose outcome is kept.
Resolving auth before each attempt is not part of what is replayed: a failure
there, such as a bearer refresh meeting a `5xx`, is raised once as itself. See
[`retry-replays-only-the-request.md`](decisions/retry-replays-only-the-request.md).

## Observability

Cross-ref: [`docs/logging.md`](logging.md).

The SDK emits structured logs whose volume is governed by a single
**logging tier**. Library consumers opt in via `SBP_LOG`; the CLI exposes
the same tiers through repeated `-v` flags.

| Term                 | Definition                                                                                                       |
| -------------------- | ---------------------------------------------------------------------------------------------------------------- |
| **Logging tier**     | Verbosity level `1`–`3` selecting how much the SDK logs. Tier 1 (`-v` / `SBP_LOG=info`) — INFO lifecycle events; tier 2 (`-vv` / `debug`) — full HTTP wire dump; tier 3 (`-vvv` / `trace`) — unlimited bodies plus `httpx`/`httpcore` DEBUG. The CLI `-v` count wins over `SBP_LOG`. |
| **HTTP heartbeat**   | The concise one-line-per-request record the transport emits at tier 1+ (`HTTP <method> <path> -> <status> (<n> ms)`); summarises a request and its outcome without the full wire dump. |
| **Per-call latency** | Wall-clock duration of a single HTTP request, measured around the transport call and reported in milliseconds on the **HTTP heartbeat** line. |

Avoid: *log level* for **Logging tier** (the SDK exposes tiers, not raw
`logging` levels), *verbose mode* (name the tier), *ping* for **HTTP
heartbeat**.

## Relationships

- A **Partner** authenticates a **Customer** via OAuth2, then operates against that customer's **Portfolios**.
- A **Portfolio** contains zero-or-more **Cash accounts**, **Security accounts**, and **Crypto accounts**.
- A **Position** belongs to one account inside a **Portfolio** and references one **Instrument** (by **ISIN**).
- An **Order** targets one **Instrument** on one **Exchange** within one **Portfolio**.
- **Calculate** and **Modify-calculate** each issue an **Exante request ID** that the matching create/modify must echo.
- A **Session** authorises every call, **Create** and **Modify** included; there is no separate order token.

## Example dialogue

> **Dev:** "When the customer hits Buy, do we send the request straight to **Create**?"
> **Domain expert:** "No — always **Calculate** first. The server returns calculated order data carrying an **exante request ID**. **Create** echoes that payload back; without the calc, the create is rejected."
> **Dev:** "Does **Create** need anything beyond the login?"
> **Domain expert:** "No. The customer approved the login in the app, and that **Session** covers **Calculate**, **Create** and **Modify** alike. It does end, though — 30 days after the login — so plan the next one before the **Session expiry**."
> **Dev:** "If the customer wants to bump the **limit price** on an `OPEN` order?"
> **Domain expert:** "Get **modification properties** to confirm `canChangeLimit`, then **calculate modification** for a fresh exante request ID, then **modify**. Don't reuse the original create's exante ID."
> **Dev:** "What about a Bitcoin order?"
> **Domain expert:** "**Instrument type** is `CRYPTO`, you must pass the **Crypto account** number, and `custodyCountry` is `DE_CRYPTO`. The ISINs are the `XC…` ones."

## Flagged ambiguities

- **"Token" is overloaded.** The OAuth pair holds two tokens with very
  different lifetimes: the **Access token** lives minutes, the **Refresh
  token** lives until the **Session expiry**. Always qualify in prose; for
  the 30-day end say **Session expiry**, not *token expiry*.
- **"Account" is overloaded.** Cash, security, and crypto accounts each have
  their own number; `customerNumber` and `custodyAccountNumber` are also
  surfaced. Prefer the qualified term over bare "account".
- **"Order model" has two wire names.** Vendor JSON uses `model` on inputs
  and `orderType` on calculated payloads — same enum, two names. Use **Order
  model** in prose.
- **Units vs numbers.** Vendor docs canonicalize on `units`; `numbers`
  appears on some calculated payloads as a synonym. Use **Units**.
- **"Transaction" means account transaction.** An account transaction is a
  cash booking. The retired `transaction-service` API defined a separate
  *approval-workflow* transaction (`PENDING`/`APPROVED`/`DENIED`/`TIMED_OUT`);
  the SDK dropped that client in 1.0, when the second factor moved into the
  login.
- **`OrderDirection` carries non-trade postings.** The enum lists
  `INTEREST`, `SEPADEBITENTRY`, etc. On a real **Order**, only `BUY`/`SELL`
  apply.
- **A vendor refusal need not carry a machine-readable code.**
  `properties.messageKey` is a discriminator when it is present, never an
  exhaustive one — the vendor documents it as accompanying *certain* errors
  only. The same underlying condition can be answered with a keyed body in one
  situation and the framework's generic `"Order invalid"` / `"Order not valid"`
  pair in another, which is what an undeliverable **SELL** does. Say a refusal
  is **keyed** or **keyless** rather than assuming a code exists, and never
  infer a specific refusal from `title`/`detail`: that pair is generic enough
  to cover a malformed request or an unsupported venue. The measured cases and
  the SDK's stance on them are in
  [`documentation_issues.md`](api_official/documentation_issues.md). Because
  the discriminator can never be exhaustive, the SDK surfaces it rather than
  hiding it behind classes: `message_key` on the caught exception is the
  supported way to tell apart every refusal the typed classes do not, and the
  partial map is affirmed as permanent in
  [`exposed-message-key-over-exhaustive-refusal-classes.md`](decisions/exposed-message-key-over-exhaustive-refusal-classes.md).
- **"Status" is overloaded on an error.** It may mean the **wire status** —
  the HTTP status of the response, `status_code` on the exception — or the
  `status` field an RFC 9457 problem document claims for itself,
  `problem_detail.status`. They agree when the vendor answers directly and
  can differ when an intermediary answers for it or relays a body under a
  status of its own. Neither is corrected to match the other. Say **wire
  status** for the first and *the document's status* for the second; a bare
  "status" on an exception means the wire status. Both are unrelated to an
  order's `status`. The choice is recorded in
  [`exposed-wire-status-and-final-attempt-over-cause-chains.md`](decisions/exposed-wire-status-and-final-attempt-over-cause-chains.md).
- **A refused logout does not mean the session had ended.** What the
  logout endpoint answers is observed, not documented. Repeating the logout
  request for a **Session** an earlier logout ended answers success (204),
  exactly like the first request. The refusals seen are real ones, an
  invalid refresh token (`400 invalid_grant`) and wrong client credentials
  (`401 unauthorized_client`), and they are examples, not a complete list;
  the SDK raises a plain `AuthenticationError` for them and keeps the
  client's tokens, because the session may still be open. What a session
  past its **Session expiry** answers was not observed. The answers are
  recorded under
  [Observed logout answers](api_official/captured_responses/README.md#observed-logout-answers).
- **"Tradeable" is overloaded — permission is not fillability.**
  **Tradeability**'s `tradeable` / `authorized` flags answer *may this
  customer trade this instrument here*. They do not answer *would an order
  placed right now execute*, and they report `true` in at least two
  situations where it would not: while the venue is shut, and for an
  instrument the environment carries no live price for. In both cases a
  `MARKET` order is **accepted and then never fills** — it rests, and is
  cancelled later.

  The two questions have different sources. Permission comes from
  `tradeability`. Whether an order will execute is a market-state question,
  and the signal for it is a **realtime quote** (`orders.calculate_realtime`):
  it refuses with `Kursabfrage fehlgeschlagen` when no live price exists,
  whatever the cause. Note that the *basic*
  calculation keeps answering in both situations and reports a last price,
  so a last-price fallback resolves a number precisely where execution is
  impossible — which is why anything deciding fillability must keep that
  fallback off.

  In prose, say **tradeable** only for the permission sense. For the other,
  say the instrument is *quoted* or *priceable*, or that the venue is
  *trading*. Both observations behind this are recorded under
  [Observed venue state](api_official/captured_responses/README.md#observed-venue-state)
  and [Observed instrument fillability](api_official/captured_responses/README.md#observed-instrument-fillability--the-sandbox-settles-one-instrument).

## Sandbox tiers

Terms used by the sandbox test suite (`tests/sandbox/`).

| Term                  | Definition                                                                                                                                                                                |
| --------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Mutating tier**     | `tests/sandbox/mutating/` — opt-in tier that creates, modifies, and cancels real orders against a dedicated portfolio (`SB_SANDBOX_MUTATING_PORTFOLIO_ID`). Not collected by CI. Distinct from `reachability` (token cascade only) and `readonly` (no state change). |
| **OrderDescriptor**   | Shared dataclass family under `tests/sandbox/mutating/_descriptors.py` describing one canonical happy-path case per **Order model** (`MarketDescriptor`, `LimitDescriptor`, `TrailingStopDescriptor`, …). Each test file exposes a module-level `CREATE_DESCRIPTORS: list[OrderDescriptor]`; appending to the list adds a case. |
| **MarketDescriptor**  | The `MARKET` flavour of **OrderDescriptor**; carries the asset, exchange, direction, units, and (for crypto) custody-country + account-number needed to build a `MARKET` calculate payload. |
| **cleanup_registry**  | Session-scoped pytest fixture in the mutating tier. Tests register each created order by **both** its id and its number; on session teardown the fixture cancels every registered order by **number** (the identifier the DELETE endpoint requires) and reconciles still-open orders by **id**. Cancel is idempotent (404 tolerated); cleanup errors are logged and never mask the original test failure. |

## Appendix: SDK type → domain term

For code-to-domain navigation only — not for use in prose.

| SDK type                      | Domain term                                       |
| ----------------------------- | ------------------------------------------------- |
| `Portfolio`                   | Portfolio                                         |
| `RestAccount`                 | Cash account                                      |
| `SecurityAccount`             | Security account                                  |
| `CryptoAccount`               | Crypto account                                    |
| `Position` / `Positions`      | Position / paginated positions                    |
| `Order` / `Orders`            | Order / paginated orders                          |
| `OrderRequest`                | Order draft (input to Calculate)                  |
| `CalculatedOrder`             | Calculated order (input to Create)                |
| `ModificationProperties`      | Modification capabilities + current values        |
| `ModificationHistory`         | Modification history                              |
| `Marketstate`                 | Market state snapshot                             |
| `Tradeability`                | Tradeability decision                             |
| `CostReport`                  | Cost report                                       |
| `Fee`                         | Fee                                               |
| `RestAccountTransaction`      | Account transaction (cash booking)                |
| `TokenResponse`               | OAuth token pair                                  |
| `SessionInvalidError`         | Session ended (past its **Session expiry**, or revoked) |
| `ProblemDetail`               | RFC 9457 error envelope                           |
| `SmartbrokerApiError`         | Public error root                                 |

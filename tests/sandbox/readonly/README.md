# Readonly sandbox tier

## Purpose

Read-only assertions against a provisioned sandbox portfolio: list
portfolios, list positions, list orders, fetch profile, fetch account
transactions, check market state and tradeability, calculate (but
*never* place) orders, and fetch cost reports. Every test in this
tier is non-mutating — no `X-2FA-TOKEN` header is sent, no order is
ever created. Distinct from the reachability tier (which only
validates token cascades) and the mutating tier (which creates,
modifies, and cancels orders against a dedicated portfolio). Not
part of CI.

Each resource is covered by **two** tests where applicable: an SDK
test (`test_*_list.py`, `test_*_get.py`, …) that drives the typed
`SmartbrokerClient` directly, and a CLI test (`test_*_cli.py`) that
spawns the installed `sbplus` entry point in a subprocess. The CLI
tests forward the sandbox env vars under their `SMARTBROKER_*`
public-CLI names (e.g. `SB_SANDBOX_BASE_URL` →
`SMARTBROKER_BASE_URL`). Both layers exercise the same underlying
HTTP path.

## Prerequisites

- **Env vars** —
  - `SB_SANDBOX_BASE_URL`, `SB_SANDBOX_CLIENT_ID`,
    `SB_SANDBOX_CLIENT_SECRET` (required; the bearer-token mint /
    PKCE cascade refuses to start without them).
  - `SB_SANDBOX_PORTFOLIO_ID` (optional; when unset, the
    `sandbox_portfolio_id` fixture resolves it from the first row of
    `portfolios.get_portfolios()`). The CLI tests **require** this to
    be set — they read it directly from the environment.
  - `SB_SANDBOX_CASH_ACCOUNT_ID` (optional; when unset, the
    `sandbox_cash_account_id` fixture resolves it from
    `profile.get_account_numbers().account_number`). Required by the
    `account-transactions` CLI test.
  - `SB_SANDBOX_ISIN`, `SB_SANDBOX_EXCHANGE` (optional; tests using
    them skip when unset — `test_cost_report_calculate`,
    `test_tradeability_check`).
  - `SB_SANDBOX_CRYPTO_ISIN` (optional; an **override**, never a
    gate). `test_marketstate_get_crypto_prices` runs either way,
    against the vendor's published sample crypto ISIN
    (`XC000A2YY6Q6`) unless this variable substitutes a different
    crypto instrument. The `marketstate` CLI test hard-codes the same
    sample ISIN and ignores the variable.
  - `SB_SANDBOX_API_KEY`, `SB_SANDBOX_AUTH_BASE_URL`, `SB_SANDBOX_ENV`
    (optional; forwarded to the CLI subprocess when set).
- **Portfolio** — a partner-provisioned sandbox portfolio with at
  least one position, one historical or pending account transaction,
  and at least one tradeable asset. A single shared portfolio across
  tiers is acceptable.
- **2FA device** — *not required*. The readonly tier touches no
  endpoint that demands an `X-2FA-TOKEN` header.
- **Bearer token** — a valid cached token from a prior
  `sbplus auth login --env=sand` run, OR willingness to complete the
  PKCE browser flow on first run (the in-process loader falls back
  automatically; no second command required).

## How to run

The bare-`--sandbox` form aliases `--sandbox=readonly`. Both
invocations are equivalent:

```bash
python tools/tests.py --sandbox
```

```bash
python tools/tests.py --sandbox=readonly
```

Run `--sandbox=reachability` first whenever credentials or the
sandbox base URL changed — a reachability failure causes every
`sandbox_readonly` test in the same session to skip with the
originating cause rather than re-fail loudly.

## Coverage is not done until a live run is green

Default network-free collection only proves these tests import; it does
**not** hit the sandbox. A change to this tier is not done until
`python tools/tests.py --sandbox=readonly` runs green against the live
sandbox. Live-only faults — a wrong CLI flag, an empty pending list
that silently skips the assertion, a live price-query error — surface
only on a real run, so treat a green live run as a done-criterion.

## CLI parity table — portfolios

| Test ID | CLI Equivalent | Expected Outcome | Notes |
| --- | --- | --- | --- |
| `test_portfolios_list.py::test_portfolios_list` | `sbplus portfolios list` | At least one `Portfolio` row with a non-empty `id` | Tracer-bullet for the full readonly path (auth → request → decode). |

## CLI parity table — positions

| Test ID | CLI Equivalent | Expected Outcome | Notes |
| --- | --- | --- | --- |
| `test_positions_list.py::test_positions_list` | `sbplus positions list --portfolio $PID` | `Positions` page rendered (zero rows is acceptable) | SDK-level. Uses the session-resolved portfolio id. |
| `test_positions_list.py::test_iter_all_yields_every_position_in_the_portfolio_exactly_once` | — | Distinct positions walked == the endpoint's reported `total` | No CLI equivalent: the CLI renders a single page. Skips below two positions — see Known absences. |
| `test_positions_list.py::test_iter_pages_covers_the_same_positions_as_a_flat_walk` | — | Every page non-empty and within `pageSize`; flattening reproduces `iter_all` | No CLI equivalent. Skips below two positions — see Known absences. |
| `test_positions_for_account_cli.py::test_positions_for_account_cli` | `sbplus positions for-account $ACCT --portfolio $PID` | Exit 0; non-empty stdout | CLI subprocess. `$ACCT` from `Portfolio.security_accounts[].accountNumber` or `crypto_accounts[].accountNumber`. |

## Known absences

This tier still takes no live drain of the positions walk, and the
absence is now **settled rather than provisional**. The portfolio
reported `total: 0` positions on 2026-08-15 (Saturday) and reported
`total: 0` again on 2026-08-17 (Monday, GETTEX trading), so both paging
tests take their data-dependent skip and this tier proves nothing about
the positions row cursor.

The weekday reading is what closes the question the earlier note left
open. A weekend reading alone could not distinguish a standing
provisioning gap from a day effect; the repeat on a trading day rules
the day effect out. Holdings are settled balances rather than live
quotes, and both runs read hundreds of orders from the same portfolio,
so the account is neither empty nor unreachable — it simply holds
nothing.

The tests are kept rather than deferred: the skip guard is honest about
what it did not observe, and they engage the moment the portfolio
reports two or more positions.

The row cursor for this endpoint is no longer carried by sibling evidence
alone. It could not be measured *here*, so it was measured read-only
against a production portfolio holding three positions — both at the
vendor level, where raw `pageOffset` requests show a 1-based row cursor
rather than a page index, and through `iter_pages` / `iter_all`
themselves at four page sizes. Both branches of the page-shape stop are
observed, no empty page is yielded, the flat walk reproduces the paged
one in server order at every page size, and this endpoint's `total` is a
true collection count on every page rather than the page length the
orders listing reports. The measurement, and why it names no
instruments, is
[Observed positions paging](../../../docs/api_official/captured_responses/README.md#observed-positions-paging--measured-on-production).
`test_orders_list.py` and `test_account_transactions_v2_sdk.py` remain
the sibling live measurements of the same vendor-wide convention.

What is still absent is an *automated* witness. The measurement above was
taken by hand, against an environment no test tier may point at.

The obvious way to close that gap does not work either, and it is worth
recording why rather than leaving it as an open suggestion. This tier
cannot create a holding, but the mutating tier can, and
`tests/sandbox/mutating/test_positions_paging.py` is written to do
exactly that — settle two equity holdings, walk the listing at
`pageSize=1`, flatten both. It skips, because **the sandbox settles
exactly one instrument**: Mercedes-Benz fills in about a second while
five other German blue chips rest `OPEN` and never fill, so a second
holding is unobtainable whatever pair is chosen. The measurement is
[Observed instrument fillability](../../../docs/api_official/captured_responses/README.md#observed-instrument-fillability--the-sandbox-settles-one-instrument).

So the absence has one cause with two faces: this tier holds nothing
because nothing was ever settled into it, and nothing can be settled
into it because only one instrument in the sandbox is fillable at all.
Both are vendor/partner provisioning, not something the suite can
arrange. Either a second priced instrument or a pre-provisioned holding
would close it, and the tests on both tiers engage by themselves when
one arrives.

Note that `SB_SANDBOX_MUTATING_PORTFOLIO_ID` currently resolves to the
same portfolio as the readonly id, so a readonly run taken while a
mutating scenario holds a position would see it — data-dependent timing,
not something either tier relies on.

## CLI parity table — orders

| Test ID | CLI Equivalent | Expected Outcome | Notes |
| --- | --- | --- | --- |
| `test_orders_list.py::test_orders_list_open` | `sbplus orders list --portfolio $PID --state open` | `Orders` page with `total >= 0` | SDK-level. `OrderDirectionFilter.ALL`. |
| `test_orders_list.py::test_orders_list_executed` | `sbplus orders list --portfolio $PID --state executed` | `Orders` page with `total >= 0` | SDK-level. `OrderDirectionFilter.ALL`. |
| `test_orders_calculate.py::test_calculate_basic_market_buy` | `sbplus orders calculate --portfolio $PID --isin US67066G1040 --exchange NAD --model MARKET --direction BUY --units 1.0` | `CalculationResponse` with non-null `order_data` and `fees` | Apple equity on `NAD`. Pure preview — no `X-2FA-TOKEN`, no placement. |
| `test_orders_calculate.py::test_calculate_realtime_buy` | `sbplus orders realtime calculate --portfolio $PID --isin DE0007100000 --exchange GETTEX --direction BUY --units 1.0` | `CalculationRealtimeResponse` with non-null `order_data` and `fees` | Realtime-pricing preview path. |

## CLI parity table — account transactions

| Test ID | CLI Equivalent | Expected Outcome | Notes |
| --- | --- | --- | --- |
| `test_account_transactions_list.py::test_account_transactions_list` | `sbplus account-transactions list $ACCT --portfolio $PID` | `AccountTransactions` with a non-null `account_transaction_list` | SDK-level. `$ACCT` is the cash settlement account id (from `sandbox_cash_account_id` fixture or `SB_SANDBOX_CASH_ACCOUNT_ID`). |
| `test_account_transactions_cli.py::test_account_transactions_list_cli` | `sbplus account-transactions list $ACCT --portfolio $PID` | Exit 0; non-empty stdout | CLI subprocess. Same shape as the SDK test, exercised via the installed entry point. |

## CLI parity table — transactions (pending)

| Test ID | CLI Equivalent | Expected Outcome | Notes |
| --- | --- | --- | --- |
| `test_transactions_pending_list.py::test_transactions_pending_list` | `sbplus transactions list-pending` | Iterable of `Transaction` rows (possibly empty) | Lists TAN-pending transactions. Distinct from `account-transactions` (cash ledger). |
| `test_transactions_status.py::test_transactions_status` | `sbplus transactions status $TXID` | `TransactionStatus` with a non-null `status` | Mints a 2FA token (one device push) when no TAN transaction is pending, so the status read is exercised rather than skipped. No depot state touched. |

## CLI parity table — profile

| Test ID | CLI Equivalent | Expected Outcome | Notes |
| --- | --- | --- | --- |
| `test_profile_get.py::test_profile_get_account_numbers` | `sbplus profile account-numbers` | `CustomerProfileAccountNumbers` with a non-empty `account_number` | SDK-level. Drives the customer-profile endpoint. |
| `test_profile_cli.py::test_profile_account_numbers_cli` | `sbplus profile account-numbers` | Exit 0; non-empty stdout containing `Account Number` | CLI subprocess. Asserts the rendered table header. |

## CLI parity table — health

| Test ID | CLI Equivalent | Expected Outcome | Notes |
| --- | --- | --- | --- |
| `test_health_get.py::test_health_check` | `sbplus health check` | Call completes without raising | SDK-level. Asserts no exception (success render). |
| `test_health_cli.py::test_health_check_cli` | `sbplus health check` | Exit 0; success glyph (`✓`) on stderr | CLI subprocess. Stderr is the success channel for `health check`. |

## CLI parity table — marketstate

| Test ID | CLI Equivalent | Expected Outcome | Notes |
| --- | --- | --- | --- |
| `test_marketstate_get.py::test_marketstate_get_crypto_prices` | `sbplus marketstate crypto-prices XC000A2YY6Q6` | `Marketstate` whose `isin` field matches the requested ISIN | Runs unconditionally against the vendor's published sample crypto ISIN; `SB_SANDBOX_CRYPTO_ISIN` substitutes a different one. |
| `test_marketstate_get.py::test_marketstate_rejects_a_securities_isin` | `sbplus marketstate crypto-prices DE0007100000` | `RetryExhaustedError` whose cause is a `ServerError` | Pins the crypto-only scope from the negative side. Costs four attempts and ~7 s of backoff — the 500 is retryable and the GET is safe. |
| `test_marketstate_cli.py::test_marketstate_crypto_prices_cli` | `sbplus marketstate crypto-prices XC000A2YY6Q6` | Exit 0; stdout contains `XC000A2YY6Q6` | CLI subprocess. Hard-codes Bitcoin's ISIN — independent of `SB_SANDBOX_CRYPTO_ISIN`. |

## CLI parity table — tradeability

| Test ID | CLI Equivalent | Expected Outcome | Notes |
| --- | --- | --- | --- |
| `test_tradeability_check.py::test_tradeability_check` | `sbplus tradeability check --portfolio $PID --isin $SB_SANDBOX_ISIN` | `Tradeability` with a non-null `tradeable` flag | Skips when `SB_SANDBOX_ISIN` is unset. |

## CLI parity table — cost report

| Test ID | CLI Equivalent | Expected Outcome | Notes |
| --- | --- | --- | --- |
| `test_cost_report_calculate.py::test_cost_report_calculate` | `sbplus orders calculate --portfolio $PID --isin $SB_SANDBOX_ISIN --exchange $SB_SANDBOX_EXCHANGE --model MARKET --direction BUY --units 1.0 > calc.json` <br>then<br> `EXANTE_ID=$(jq -r .order_data.exante_request_id calc.json) && sbplus cost-report estimate --portfolio $PID --exante-request-id $EXANTE_ID` | `CostReport` with a non-null `order_data` | Two-step: calculate to obtain `exante_request_id`, then fetch the cost estimate. Skips when either env var is unset. |

# Mutating sandbox tier

## Purpose

End-to-end exercises that *mutate* the sandbox account: create, modify,
and cancel orders against the dedicated mutating portfolio. Distinct
from the readonly tier (which never mutates) and the reachability tier
(which validates token cascades only). Not part of CI.

All three resources under test (`orders.place`, `order_modifications.modify_order`,
`orders.cancel`) require an `X-2FA-TOKEN` header. The 2FA token is minted
in-process by the session fixture — no separate command required. The
shared `cleanup_registry` fixture cancels every registered order on
session teardown; cancel is idempotent (404 tolerated).

## Relationship to the captured-responses corpus

This tier and the `capture_responses` operator
(`python -m tests.sandbox.capture_responses`) are tightly coupled, not
parallel-but-separate. They share the same SELL resting descriptors
(identical names — `limit_sell_basic`, `stop_loss_sell_basic`,
`stop_limit_sell_basic`, `oco_sell_basic`,
`trailing_stop_loss_sell_basic`), the same `bracket_resting_sell` helper
(`_bracketing.py`), the same `_cleanup_registry.py`, and the same
`MERCEDES_BENZ_GETTEX` asset (`_assets.py`). The split is by **role**,
not by fixtures:

| | This tier (`--sandbox=mutating`) | `capture_responses` operator |
| --- | --- | --- |
| Role | Behavioral test **+ corpus guard** | Corpus **producer** |
| On error | Hard-fail (pytest) | Best-effort — records the error body as observed reality |
| Writes the corpus? | No — asserts the committed files exist and are redacted | Yes — drives the SDK, redacts, writes `docs/api_official/captured_responses/` |
| Asset | `MERCEDES_BENZ_GETTEX` (+ Bitcoin/`HYPHE` for the crypto MARKET path, + `DEUTSCHE_TELEKOM_GETTEX` for the two-holding positions scenario) | `MERCEDES_BENZ_GETTEX` |

Concretely, a per-model SELL tracer such as `test_stop_loss_sell_basic`
drives the same live `bracket_resting_sell` cycle the operator uses, then
asserts that the committed
[`captured_responses/<model>/sell/`](../../../docs/api_official/captured_responses/README.md)
files exist and that the modify-stage files are redacted. The operator
regenerates those files; this tier proves the round-trip still works and
that the committed corpus stays complete and clean.

Why they stay separate, rather than one run that both asserts and writes:

- **Failure semantics clash.** The operator must keep going and record
  error bodies as observed reality; the tests must hard-fail.
- **Side-effects differ.** Pytest must not rewrite the committed,
  redacted, reviewed corpus as a side-effect of a normal run.

There is no fixture duplication to eliminate — the descriptor, bracket,
cleanup, and asset layers are already shared. The cost of the split is
one extra live cycle when you run both; each is individually net-zero.

## Prerequisites

- **Env vars** — `SB_SANDBOX_MUTATING_PORTFOLIO_ID` (required). The
  value MAY equal the readonly tier's portfolio id — sharing one
  portfolio across tiers is a valid configuration.
  `SB_SANDBOX_RUN_ID` (optional; auto-generated short uuid if absent
  and logged at session start). Every payload carrying a resting price
  varies with it, so the vendor's duplicate-order guard never sees two
  runs as a repeat — pin it to replay a failing node with the exact
  payload it submitted.
- **Portfolio** — partner-team-provisioned, funded, with tradeable
  assets covering the descriptors below (Mercedes-Benz equity
  `DE0007100000` on `GETTEX`; Deutsche Telekom equity `DE0005557508` on
  `GETTEX` for the two-holding positions scenario; and — for the MARKET
  crypto leg — Bitcoin `XC000A2YY6Q6` on `HYPHE` with a `DE_CRYPTO`
  custody account). A single shared portfolio across tiers is
  acceptable. Every descriptor trades exactly the size it declares.

### How duplicate payloads are avoided

The vendor rejects an order whose details repeat one it has already
seen, and the guard fires on `place` — an identical `calculate` is
answered normally, so a repeat cannot be detected before submitting.

Two mechanisms cover it, split by what a model can afford to vary:

| Models | Mechanism |
|---|---|
| LIMIT, STOP_LOSS, STOP_LIMIT, OCO, TRAILING_STOP_LOSS | The resting price is moved by whole ticks derived from the run id. Free — the order rests far from spot either way. |
| MARKET, QUOTE | Nothing is varied. Their duplicates are absorbed by `submit_with_retry`, which waits and resubmits. |

MARKET and QUOTE carry no resting price, and order size — the only
other field not under test — cannot serve. The vendor rejects a
fractional equity size outright (measured: `1.0` and `2.0` calculate,
`1.0001` and `1.5` return 400), and whole units cost real money for a
range too small to discriminate across a run's placement sites.

The guard clears quickly — measured at under four seconds against the
sandbox — which the existing five-attempt, 2 s retry window covers
several times over. Absorption has been observed end to end, not only
inferred: two identical MARKET BUYs placed back to back drew a 400
`Duplicate order` on the second, which `submit_with_retry` swallowed and
resubmitted successfully 4.1 s later. The paired closing SELLs collided
the same way and recovered the same way, so both directions are covered.
Each absorb is logged at INFO — deliberately below the strict-log
guard's WARNING threshold, since a warning would fail the very test the
retry just rescued.
- **2FA device** — push-notification capable; the test session prompts
  for approval on first mint and refreshes via
  `PATCH /token-service/api/v1/{id}` before expiry.
- **Bearer token** — a valid cached token from a prior
  `sbplus auth login --env=sand` run, OR willingness to complete the
  PKCE browser flow on first run (the session fixture invokes it
  in-process automatically; no second command required).

## How to run

```bash
python tools/tests.py --sandbox=mutating
```

Run the reachability 2FA probe first to confirm the 2FA cascade works
end-to-end against the live sandbox:

```bash
python tools/tests.py --sandbox=reachability \
    tests/sandbox/reachability/test_2fa_token_mintable.py
```

## Coverage is not done until a live run is green

Collecting these tests with the default network-free `pytest` run only
proves they import and parametrize; it does **not** exercise the live
sandbox. A change to this tier — a new tracer, descriptor, or bracket
step — is not done until `python tools/tests.py --sandbox=mutating`
runs green against the live sandbox (bearer minted, 2FA approved).
Live-only faults — a wrong harness path, a settlement/timing race on
the flatten leg, a rejected order — surface only here, never in the
network-free suite. Treat a green live run as a done-criterion, not an
optional follow-up.

**Which day you run it on changes what green means.** The tier reads
whether the exchange is trading from the vendor (`tests/sandbox/_venue.py`)
and skips its fill-dependent tests while the venue is shut, so a green
closed-venue run is a *thinner* run, not an equivalent one — 13 of the
selected tests skip. Both states have been observed against the live
sandbox and are recorded, with the reading each produced, under
[Observed venue state](../../../docs/api_official/captured_responses/README.md#observed-venue-state).
A trading-day run is what exercises the fills, and it is where a claim
that the tier is fully covered has to come from.

## Test structure

Every model file (`test_<model>.py`) follows the same shape. All
descriptors trade **Mercedes-Benz on `GETTEX`** (ISIN `DE0007100000`);
MARKET additionally carries a **Bitcoin/`HYPHE`** crypto descriptor that
skips when the portfolio has no provisioned crypto account. Resting price
levels are **spot-relative** — each descriptor expresses its limit / stop
as a percentage above or below the live spot, resolved at runtime, so the
order queues rather than fills.

Test functions per file:

- **`test_create`** *(MARKET, LIMIT, STOP_LIMIT, OCO, QUOTE)* — calculate
  → place a BUY, assert an order id, register it for cleanup. MARKET and
  QUOTE fill synchronously and are flattened by a closing MARKET-SELL;
  LIMIT / STOP_LIMIT / OCO queue and are cancelled at teardown. STOP_LOSS
  and TRAILING_STOP_LOSS have **no** `test_create` — their sole descriptor
  is the SELL one driven by the bracket tracer below.
- **`test_<model>_sell_basic`** *(LIMIT, STOP_LOSS, STOP_LIMIT, OCO,
  TRAILING_STOP_LOSS)* — the resting-SELL bracket tracer. Runs
  `bracket_resting_sell`: MARKET-BUY inventory → place resting SELL → read
  modification-properties → calculate-modification → modify → cancel →
  closing MARKET-SELL. Then asserts the committed
  `captured_responses/<model>/sell/` corpus carries `POST_calculate.json`,
  `POST_place.json`, `GET_modification-properties.json`,
  `POST_calculate_modification.json`, and `POST_modify.json`, and that the
  two modify-stage files are redacted. **This is where the live
  modify-stage actually runs.**
- **`test_modification_properties`** — place the order (SELL-only models
  bracket-acquire inventory first), read modification-properties, assert
  the modifiable-field list is well-formed. SELL-only models flatten
  afterward.
- **`test_modify`** — *intentionally inert today.* The original intent
  was a per-field modify check: live-discover each order's modifiable
  fields, then parametrize one modify case per `(descriptor, field)`
  pair. The scaffold (`_discover_modify_cases` → `pytest_generate_tests`
  → `test_modify`) is still wired, but `_discover_modify_cases` returns
  an empty list. That is deliberate: pytest **collection must stay
  network-free**, and live field discovery would have to call the vendor
  during collection. So `test_modify` collects **zero cases**, and the
  empty `parametrize` leaves a `[NOTSET]` placeholder that the sibling
  `conftest.py` deselects. Live modify-stage coverage therefore comes
  from the SELL bracket tracers above, not from here.

**Reviving the per-field scaffold.** Replace the network-free
`_discover_modify_cases` stub with a **static `(model, field)` matrix** —
hard-code the modifiable fields each model exposes instead of discovering
them live. Collection stays network-free, while `test_modify`
parametrizes one real case per pair. `_example_value_for_field` already
maps the known fields (`limit`, `validity_type`, `validity_date_time`) to
new values; extend its whitelist as the matrix grows.

### Scenario tests, which are not model-shaped

One file in this tier is not a model tracer. `test_positions_paging.py`
exists because a paged listing cannot be witnessed without enough rows to
page, and this is the only tier that can create them.

- **`test_the_page_walk_advances_across_two_live_holdings`** — settles a
  MARKET BUY in **two** equities (`MERCEDES_BENZ_GETTEX` and
  `DEUTSCHE_TELEKOM_GETTEX`), walks `positions.iter_pages` at
  `pageSize=1`, then flattens both with closing MARKET SELLs and reads
  the depot back to prove it. Requires an open venue — both legs must
  actually fill.

Two rows is the minimum that proves anything: it advances the row cursor
off its first row and takes the walk's stopping condition on a page the
server served, neither of which a single holding can do. The readonly
tier's own walk tests cannot supply this — they never place an order, and
the portfolio reports no positions on a trading day or a closed one (see
[the readonly tier's Known absences](../readonly/README.md#known-absences)).

**This scenario does not run against the sandbox today, and the reason is
measured.** The sandbox settles exactly one instrument: Mercedes-Benz
fills in about a second, while five other German blue chips — Deutsche
Telekom, SAP, Siemens, Allianz and BASF — were each accepted and then
rested `OPEN` without ever filling. Two settled holdings are therefore
unobtainable here whatever pair is chosen, so the scenario takes its
quote guard and skips, naming the instrument. The full measurement is
[Observed instrument fillability](../../../docs/api_official/captured_responses/README.md#observed-instrument-fillability--the-sandbox-settles-one-instrument).
It engages by itself once a second instrument gets a price feed.

Meanwhile the claims it makes have been checked by hand, read-only,
against a production portfolio holding three positions — the row cursor,
both branches of the page-shape stop, the absence of a yielded empty
page, and a trustworthy `total`. See
[Observed positions paging](../../../docs/api_official/captured_responses/README.md#observed-positions-paging--measured-on-production).
That measurement is what this scenario would automate; it is not a
substitute for it, because no test tier may point at that environment.

The second holding is a **second equity, not the crypto leg**. No sandbox
portfolio carries a crypto account, so a crypto BUY cannot settle and the
walk would be left with one row. `DEUTSCHE_TELEKOM_GETTEX` was chosen on
observed evidence — the captured account-transactions corpus records a
settled BUY booking for that ISIN on this account — and it shares GETTEX
with the reference equity, so one venue probe governs both legs.

The scenario **skips rather than asserts** on two preconditions, because
each is a portfolio configuration rather than a paging defect: either
instrument not being quotable, and a depot that already holds a position
this scenario did not place. A single-page pass must never be reported as
a walk.

The quotable check is a **realtime-quote probe, not a `tradeability`
check**, and that distinction is measured rather than assumed. On
2026-08-17, with GETTEX trading, `tradeability` reported
`tradeable: true` and `buy.authorized: true` for Deutsche Telekom while
`orders.calculate_realtime` refused it with `Kursabfrage fehlgeschlagen`
— and a MARKET BUY placed on that reading was accepted and then
**cancelled unfilled**. A live quote is what a MARKET order fills
against, so it is the only signal that answers "will this leg settle".
The probe deliberately runs with the last-price fallback **off**: the
basic calculation answers for an unquoted instrument and reports a last
price, so leaving the fallback on would resolve a number for exactly the
instruments the guard exists to reject.

Cleanup: the session-scoped `cleanup_registry` cancels every registered
order and flattens every registered open position on teardown — cancel is
idempotent (404 tolerated), errors are logged and never mask the original
test failure.

Three details of that teardown are load-bearing:

- **Every order is cancelled, filling models included.** A MARKET or
  QUOTE order that has settled by teardown answers the DELETE with
  *order not found*, which cleanup tolerates. The same order on a closed
  venue never filled and is still resting, and the flatten cannot
  recover it — the depot shows no position to sell. Cancelling
  unconditionally costs one request and is what keeps that order from
  leaking; `assert_drained` re-issues the cancel once more before it
  reports a leak.
- **The open-orders listing is paged.** Leak detection walks every page:
  a single request sees twenty orders, which a portfolio carrying a
  backlog from an earlier failed run exceeds — hiding the leak the check
  exists to find.
- **The flatten nets out reservations.** A resting SELL holds its units
  against the depot, and the vendor rejects a closing SELL that asks for
  more than the unreserved remainder ("exceeds available units") in full
  rather than partially. The flatten sells `held − reserved` and logs
  when nothing is left to sell.

## CLI parity

Each tracer maps onto `sbplus` commands. `orders calculate` prints the
calculated order JSON to stdout — redirect to a file (or pipe with
`--order-data-file -`) before `orders place`:

```bash
sbplus orders calculate --portfolio $PID --isin DE0007100000 \
    --exchange GETTEX --model <MODEL> --direction <DIR> --units <UNITS> \
    [price flags] > calc.json
sbplus orders place --portfolio $PID --order-data-file calc.json
```

The vendor requires `--custody-country DE` on every **SELL** payload
(equity); BUY equity omits it. The crypto MARKET leg adds
`--custody-country DE_CRYPTO --account-number $CRYPTO_ACCT` (the crypto
account number from `sbplus portfolios list`).

Shared steps, identical across models:

| Step | CLI |
| --- | --- |
| Modification properties | `sbplus orders modification properties $PID $OID` |
| Modify (calculate → modify) | `sbplus orders modification calculate $PID $OID --order-data-file mod.json` then `sbplus orders modification modify $PID $OID --order-data-file mod.json` |
| Cancel (cleanup) | `sbplus orders cancel <order-id> --portfolio $PID` (idempotent, 404 tolerated) |

Per-model `calculate` parameters. Price levels are shown as the
descriptor's spot-relative intent (pass a concrete value on the CLI):

| Model | `--model` | Direction(s) under test | Price flags | Notes |
| --- | --- | --- | --- | --- |
| MARKET | `MARKET` | BUY (equity + crypto) | — | Fills synchronously, flattened by a closing SELL. Crypto leg uses Bitcoin `XC000A2YY6Q6`/`HYPHE`, `--units 0.001`, and the crypto custody/account flags; skipped when no crypto account is provisioned. |
| LIMIT | `LIMIT` | BUY create (limit ≈20% below spot); SELL tracer (limit ≈20% above spot) | `--limit` | Sub-/above-spot so the order queues. |
| STOP_LOSS | `STOP_MARKET` | SELL tracer (stop ≈20% below spot) | `--stop-limit` | SDK/API enum is `STOP_MARKET`; the domain calls it STOP_LOSS. No BUY `test_create`. |
| STOP_LIMIT | `STOP_LIMIT` | BUY create (stop ≈30% / limit ≈35% below spot); SELL tracer (stop ≈20% / limit ≈25% below spot) | `--stop-limit --limit` | |
| TRAILING_STOP_LOSS | `TRAILING_STOP_LOSS` | SELL tracer (trailing 10%, stop ≈20% below spot) | `--trailing-stop 10.0 --trailing-stop-type PERCENTAGE --stop-limit` | No BUY `test_create`. SELL tracer is `xfail(strict=False)` — vendor returns HTTP 400 on calculate-modification (`canChangeTrailingStop: false`); see #446. |
| OCO | `ONE_CANCELS_THE_OTHER` | BUY create (limit ≈10% below / stop ≈80% above spot); SELL tracer (limit ≈20% above / stop ≈20% below spot) | `--limit --stop-limit` | SELL tracer is `xfail(strict=False)` — vendor returns HTTP 400 on calculate-modification at the gateway; see #432. |
| QUOTE | `QUOTE` | BUY (realtime) | — | Uses the realtime endpoints — `sbplus orders realtime calculate …` then `sbplus orders realtime place … --yes`. Fills synchronously; flattened by a closing SELL. Exposes zero modifiable fields, so `test_modify` collects no cases. |

### Scenario parity

| Test ID | CLI Equivalent | Expected Outcome | Notes |
| --- | --- | --- | --- |
| `test_positions_paging.py::test_the_page_walk_advances_across_two_live_holdings` | Partial — the four order legs are `MARKET` rows above (BUY then SELL, once per equity, `--units 1.0`, `--custody-country DE` on the SELLs); the walk itself has none | Two non-empty pages at `pageSize=1` carrying distinct rows; `iter_all` reproduces their flattening in order; the rows walked equal the reported `total`; the depot holds neither instrument afterwards | No CLI equivalent for the walk: `sbplus positions list` renders a single page and exposes no page iterator. `DE0005557508` on `GETTEX` is the second equity. Skips on a closed venue, on either instrument not being MARKET-buyable, or on a depot that already holds a foreign position. |

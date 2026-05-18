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

## Prerequisites

- **Env vars** — `SB_SANDBOX_MUTATING_PORTFOLIO_ID` (required). The
  value MAY equal the readonly tier's portfolio id — sharing one
  portfolio across tiers is a valid configuration.
  `SB_SANDBOX_RUN_ID` (optional; auto-generated short uuid if absent
  and logged at session start).
- **Portfolio** — partner-team-provisioned, funded, with tradeable
  assets covering the descriptors below (Apple equity on `NAD`, Bitcoin
  crypto on `HYPHE` with a `DE_CRYPTO` custody account). A single
  shared portfolio across tiers is acceptable.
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

## CLI parity table — MARKET

| Test ID | CLI Equivalent | Expected Outcome | Notes |
| --- | --- | --- | --- |
| `test_market.py::test_create[market_buy_equity]` | `sbplus orders calculate --portfolio $PID --isin US67066G1040 --exchange NAD --model MARKET --direction BUY --units 1.0 > calc.json` <br>then<br> `sbplus orders place --portfolio $PID --order-data-file calc.json` | Order id returned; registered for cleanup | Apple equity. `orders calculate` prints JSON to stdout — redirect to `calc.json` (or pipe with `--order-data-file -`) before `orders place`. |
| `test_market.py::test_create[market_buy_crypto]` | `sbplus orders calculate --portfolio $PID --isin XC000A2YY6Q6 --exchange HYPHE --model MARKET --direction BUY --units 0.001 --custody-country DE_CRYPTO --account-number $CRYPTO_ACCT > calc.json` <br>then<br> `sbplus orders place --portfolio $PID --order-data-file calc.json` | Order id returned; registered for cleanup | Bitcoin crypto. `$CRYPTO_ACCT` is the crypto account number from `sbplus portfolios list`. |
| `test_market.py::test_modification_properties[market_buy_equity]` | `sbplus orders modification properties $PID $OID` | Modification-properties response with `capabilities` and `order_data` | Equity. Positional args, no flags. |
| `test_market.py::test_modification_properties[market_buy_crypto]` | `sbplus orders modification properties $PID $OID` | Modification-properties response with `capabilities` and `order_data` | Crypto. Positional args, no flags. |
| `test_market.py::test_modify[*]` | `sbplus orders modification calculate $PID $OID --order-data-file mod.json` <br>then<br> `sbplus orders modification modify $PID $OID --order-data-file mod.json` | Modified order returned (id matches the original) | One row per modifiable field surfaced by `get_modification_properties` at runtime. Collects zero rows when the vendor reports no modifiable fields. |
| `cleanup_registry teardown` | `sbplus orders cancel <order-id> --portfolio $PID` | Order cancelled (404 tolerated) | Per-order, idempotent. Session-scoped teardown cancels every id registered during the run; errors are logged, never suppress the original test failure. |

## CLI parity table — LIMIT

| Test ID | CLI Equivalent | Expected Outcome | Notes |
| --- | --- | --- | --- |
| `test_limit.py::test_create[limit_buy_basic]` | `sbplus orders calculate --portfolio $PID --isin US67066G1040 --exchange NAD --model LIMIT --direction BUY --units 1.0 --limit 150.0 > calc.json` <br>then<br> `sbplus orders place --portfolio $PID --order-data-file calc.json` | Order id returned; registered for cleanup | Apple equity, sub-market limit so the order queues rather than fills immediately. |
| `test_limit.py::test_modification_properties[limit_buy_basic]` | `sbplus orders modification properties $PID $OID` | Modification-properties response with `capabilities` and `order_data` | Positional args, no flags. |
| `test_limit.py::test_modify[limit_buy_basic-*]` | `sbplus orders modification calculate $PID $OID --order-data-file mod.json` <br>then<br> `sbplus orders modification modify $PID $OID --order-data-file mod.json` | Modified order returned (id matches the original) | One row per modifiable field surfaced by `get_modification_properties` at runtime. Collects zero rows when the vendor reports no modifiable fields. |

## CLI parity table — STOP_LOSS

| Test ID | CLI Equivalent | Expected Outcome | Notes |
| --- | --- | --- | --- |
| `test_stop_loss.py::test_create[stop_loss_basic]` | `sbplus orders calculate --portfolio $PID --isin US67066G1040 --exchange NAD --model STOP_MARKET --direction BUY --units 1.0 --stop-limit 100.0 > calc.json` <br>then<br> `sbplus orders place --portfolio $PID --order-data-file calc.json` | Order id returned; registered for cleanup | Apple equity, sub-market stop trigger. SDK/API enum is `STOP_MARKET`; business domain calls this STOP_LOSS. |
| `test_stop_loss.py::test_modification_properties[stop_loss_basic]` | `sbplus orders modification properties $PID $OID` | Modification-properties response with `capabilities` and `order_data` | Positional args, no flags. |
| `test_stop_loss.py::test_modify[stop_loss_basic-*]` | `sbplus orders modification calculate $PID $OID --order-data-file mod.json` <br>then<br> `sbplus orders modification modify $PID $OID --order-data-file mod.json` | Modified order returned (id matches the original) | One row per modifiable field surfaced by `get_modification_properties` at runtime. Collects zero rows when the vendor reports no modifiable fields. |

## CLI parity table — STOP_LIMIT

| Test ID | CLI Equivalent | Expected Outcome | Notes |
| --- | --- | --- | --- |
| `test_stop_limit.py::test_create[stop_limit_basic]` | `sbplus orders calculate --portfolio $PID --isin US67066G1040 --exchange NAD --model STOP_LIMIT --direction BUY --units 1.0 --stop-limit 100.0 --limit 95.0 > calc.json` <br>then<br> `sbplus orders place --portfolio $PID --order-data-file calc.json` | Order id returned; registered for cleanup | Apple equity, sub-market stop trigger and limit so the order queues rather than fills immediately. |
| `test_stop_limit.py::test_modification_properties[stop_limit_basic]` | `sbplus orders modification properties $PID $OID` | Modification-properties response with `capabilities` and `order_data` | Positional args, no flags. |
| `test_stop_limit.py::test_modify[stop_limit_basic-*]` | `sbplus orders modification calculate $PID $OID --order-data-file mod.json` <br>then<br> `sbplus orders modification modify $PID $OID --order-data-file mod.json` | Modified order returned (id matches the original) | One row per modifiable field surfaced by `get_modification_properties` at runtime. Collects zero rows when the vendor reports no modifiable fields. |

## CLI parity table — TRAILING_STOP_LOSS

| Test ID | CLI Equivalent | Expected Outcome | Notes |
| --- | --- | --- | --- |
| `test_trailing_stop_loss.py::test_create[trailing_stop_loss_basic]` | `sbplus orders calculate --portfolio $PID --isin US67066G1040 --exchange NAD --model TRAILING_STOP_LOSS --direction BUY --units 1.0 --trailing-stop 10.0 --trailing-stop-type ABSOLUTE --stop-limit 15.0 > calc.json` <br>then<br> `sbplus orders place --portfolio $PID --order-data-file calc.json` | Order id returned; registered for cleanup | Apple equity, absolute trailing stop of $10 with $15 floor. |
| `test_trailing_stop_loss.py::test_modification_properties[trailing_stop_loss_basic]` | `sbplus orders modification properties $PID $OID` | Modification-properties response with `capabilities` and `order_data` | Positional args, no flags. |
| `test_trailing_stop_loss.py::test_modify[trailing_stop_loss_basic-*]` | `sbplus orders modification calculate $PID $OID --order-data-file mod.json` <br>then<br> `sbplus orders modification modify $PID $OID --order-data-file mod.json` | Modified order returned (id matches the original) | One row per modifiable field surfaced by `get_modification_properties` at runtime. Collects zero rows when the vendor reports no modifiable fields. |

## CLI parity table — OCO

| Test ID | CLI Equivalent | Expected Outcome | Notes |
| --- | --- | --- | --- |
| `test_oco.py::test_create[oco_basic]` | `sbplus orders calculate --portfolio $PID --isin US67066G1040 --exchange NAD --model ONE_CANCELS_THE_OTHER --direction BUY --units 1.0 --limit 135.0 --stop-limit 160.0 > calc.json` <br>then<br> `sbplus orders place --portfolio $PID --order-data-file calc.json` | Order id returned; registered for cleanup | Apple equity, sub-market limit and above-market stop-limit so both legs queue rather than trigger immediately. |
| `test_oco.py::test_modification_properties[oco_basic]` | `sbplus orders modification properties $PID $OID` | Modification-properties response with `capabilities` and `order_data` | Positional args, no flags. |
| `test_oco.py::test_modify[oco_basic-*]` | `sbplus orders modification calculate $PID $OID --order-data-file mod.json` <br>then<br> `sbplus orders modification modify $PID $OID --order-data-file mod.json` | Modified order returned (id matches the original) | One row per modifiable field surfaced by `get_modification_properties` at runtime. Collects zero rows when the vendor reports no modifiable fields. |

## CLI parity table — QUOTE

| Test ID | CLI Equivalent | Expected Outcome | Notes |
| --- | --- | --- | --- |
| `test_quote.py::test_create[quote_basic]` | `sbplus orders realtime calculate --portfolio $PID --isin DE0007100000 --exchange EDG --model QUOTE --direction BUY --units 1.0 > calc.json` <br>then<br> `sbplus orders realtime place --portfolio $PID --order-data-file calc.json --yes` | Order id returned; registered for cleanup | Mercedes-Benz Group AG on EDG. QUOTE dispatches through the realtime endpoints (`/orders/calculate/realtime`, `/orders/create/realtime`) since #282 — not the basic flow. `US67066G1040` / `NAD` does not return a live realtime quote against the current sandbox; EDG + `DE0007100000` is the canonical example from Bruno. |
| `test_quote.py::test_modification_properties[quote_basic]` | `sbplus orders modification properties $PID $OID` | Modification-properties response with `capabilities` and `order_data` | Positional args, no flags. QUOTE is expected to expose zero modifiable fields; `test_modify` collects no cases for this model. |

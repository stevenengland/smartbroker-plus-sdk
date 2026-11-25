# sbplus reference

Consult this when `SKILL.md` does not already answer the question. Every
command below is still subject to the one rule: pipe it through
`redact.py`, and send stderr to a file.

## Global options

Set on `sbplus` itself, before the command group.

| Option | Environment variable | Notes |
|---|---|---|
| `-o`, `--output` | `SMARTBROKER_OUTPUT` | `table`, `wide`, `detail`, `json`. Use `json`. |
| `--env` | `SMARTBROKER_ENV` | `sand` or `prod`. |
| `--base-url` | `SMARTBROKER_BASE_URL` | Overrides the URL derived from `--env`. |
| `--auth-base-url` | `SMARTBROKER_AUTH_BASE_URL` | Authorization server override. |
| `--client-id` | `SMARTBROKER_CLIENT_ID` | OAuth2 client id. |
| `--client-secret` | `SMARTBROKER_CLIENT_SECRET` | OAuth2 client secret. Never print it. |
| `--cache-dir` | `SMARTBROKER_CACHE_DIR` | Token cache location. |
| `--timeout` | `SMARTBROKER_TIMEOUT` | Seconds; default 30. |
| `--non-interactive` | `SMARTBROKER_NON_INTERACTIVE` | Fail instead of prompting. Set this. |
| `-v` / `-vv` / `-vvv` | `SBP_LOG` | **Never use.** Unscrubbed wire dump to stderr. |

Per-command options with an environment fallback: `--portfolio`
(`SMARTBROKER_PORTFOLIO`), `--account` (`SMARTBROKER_ACCOUNT`),
`--exchange` (`SMARTBROKER_EXCHANGE`), `--page-size`
(`SMARTBROKER_PAGE_SIZE`). Let the environment supply the identifiers.

## Command map

| Command | What it does |
|---|---|
| `auth login` | OAuth2 PKCE browser flow; caches the token. |
| `auth logout` | Remove cached tokens. |
| `auth status` | Show authentication state (no token values). |
| `auth list` | List cached credentials. |
| `auth use <alias>` | Switch the active credential. |
| `auth refresh` | Refresh the bearer token. |
| `auth 2fa create [--wait[=N]]` | Mint a 2FA token; `--wait` polls for APPROVED. |
| `auth 2fa status` | Bearer + 2FA token state. |
| `auth 2fa refresh` | PATCH the cached 2FA token, persist the new expiry. |
| `health check` | Probe API reachability. |
| `profile account-numbers` | Account numbers for the authenticated profile. |
| `portfolios list` | All portfolios. |
| `portfolios get --portfolio <id>` | One portfolio. |
| `positions list` | Positions in a portfolio. |
| `positions get <isin>` | One position. |
| `positions for-account --account <n>` | Positions scoped to one account. |
| `orders list` | Orders; `--state open\|executed\|all`, plus date, ISIN, exchange and paging filters. |
| `orders get <order_number>` | One order by number. |
| `orders get-by-id <internal_id>` | One order by `Order.id`. |
| `orders search KEY<OP>VALUE...` | See the search syntax below. |
| `orders calculate` | Price an order before placing it. |
| `orders place --order-data-file <f>` | Place a calculated order. Needs 2FA. |
| `orders cancel <order_number>` | Cancel an open order. Needs 2FA. |
| `orders modification properties <order_id>` | What may be changed on this order. |
| `orders modification history <order_id>` | Past modifications. |
| `orders modification calculate` | Price a modification. |
| `orders modification modify` | Apply it. Needs 2FA. |
| `orders realtime calculate` / `realtime place` | Live-priced order round trip. |
| `tradeability check --isin <isin>` | Whether an instrument can be traded. |
| `cost-report estimate` | Cost estimation for an order. |
| `transactions list-pending` | Pending TAN transactions. |
| `transactions status` | Status of one transaction. |
| `account-transactions list` | Account transaction history. |
| `marketstate crypto-prices` | Live crypto pricing by ISIN. |
| `exchange-mapping list` | Exchange short codes. |

### Order search syntax

Positional tokens of the form `key<op>value`, combined with AND.

- Operators: `=` equality, `~` case-insensitive substring, `>=` and `<=`
  bounded range.
- Keys: `id`, `number`, `isin`, `asset_name`, `exchange`, `status`,
  `direction`, `model`, `units`, `creation_date_time`.

Quote each token so the shell does not eat the operator:
`sbplus orders search 'status=OPEN' 'units>=10'`.

### Order models

`market`, `limit`, `stop_market`, `stop_limit`, `trailing_stop_loss`,
and OCO. `--limit` is required for `limit`, `--stop-limit` for the stop
variants, and `--trailing-stop` with `--trailing-stop-type`
(`absolute` or `percentage`) for `trailing_stop_loss`.

## Exit codes

| Code | Meaning | What to do |
|---|---|---|
| 0 | Success | — |
| 1 | Unclassified failure | Read the redacted stderr file. |
| 2 | Configuration, authentication or authorization | `sbplus auth login`, or ask for the missing configuration. |
| 3 | Not found | The identifier does not exist in this environment. |
| 4 | Validation | The request was malformed; check required options for the order model. |
| 5 | Server error | Vendor-side. Retry once, then report. |
| 6 | 2FA required or stale | Run the 2FA recipe in SKILL.md with `create --wait`, and ask the operator to approve. |
| 7 | Retries exhausted | Usually a slow sandbox. Raise `--timeout` and retry once. |
| 8 | Network | Connectivity; not something to work around. |
| 9 | Response parse | The API returned an unexpected shape. Report it. |
| 10 | Price query failed | No live price was available — the venue may be shut, or the quote path may have failed. Not a malformed request. Retry later; do not treat it as proof the venue is closed. |
| 130 | Interrupted | — |

## The 401 cascade

A guarded command can fail for two different reasons that look alike. The
bearer token and the 2FA token expire independently. Every `2fa` fix
below means the 2FA recipe in SKILL.md — piped through the filter, with
the console widened — never a bare `auth 2fa` call, which prints
the token id unmasked.

| Symptom | Cause | Fix |
|---|---|---|
| Exit 6, no prompt | 2FA token stale or invalid, `--non-interactive` set | The 2FA recipe, `create` |
| Exit 6 straight after `2fa create` | The bearer is also expired | `sbplus auth login`, then the 2FA recipe, `create` |
| `No cached 2FA token. Run 'sbplus auth 2fa create' first.` | `2fa refresh` called before `create` | The 2FA recipe, `create` |
| Interactive prompt "Start a fresh 2FA flow?" | 2FA failure without `--non-interactive` | Run `2fa create` yourself instead of answering blind |
| Browser hangs on `127.0.0.1:8765/callback` (sand) or `127.0.0.1:9442/reachme` (prod), then `Authorization timed out` | Login opened a browser; the callback port is not reaching the listener | Hand this back to the operator — it is a port-forwarding problem on their machine |

Anything involving a browser is the operator's to run, not yours.

## Masked and kept fields

The filter is an allowlist. `PUBLIC_FIELDS` in `redact.py` enumerates
every wire name the SDK models are known to emit and judged safe;
`PLACEHOLDERS` names the sensitive ones. **Anything in neither list is
replaced with `<REDACTED>`.**

| Wire field | Result |
|---|---|
| `accountNumber`, `accountNumberForPayment`, `account_number`, `custodyAccountNumber`, `customerNumber`, `counterPartyAccountNumber` | `<ACCOUNT_NUMBER>` |
| `accountId`, `customerId` | `<ACCOUNT_ID>` |
| `portfolioId`, `depotNumber` | `<PORTFOLIO_ID>` |
| `profileId` | `<PROFILE_ID>` |
| `deviceId` | `<DEVICE_ID>` |
| `iban` | `<IBAN>` |
| `customerName`, `counterPartyName`, `firstName`, `lastName`, `accountName`, `portfolioName` | `<CUSTOMER_NAME>` |
| `access_token`, `refresh_token`, `token` | `<TOKEN>` |
| `bookingText`, `comment1`–`comment4` | `<FREE_TEXT>` |
| `instance` (problem-details request path) | `<REQUEST_PATH>` |
| `id` on a portfolio-shaped object | `<PORTFOLIO_ID>` |
| `value` on a `key`/`value` detail pair | `<FREE_TEXT>` |
| `id`, `number` on an order | kept |
| `isin`, `exchange`, `units`, prices, fees, `status`, dates, currencies | kept |
| `partialExecutionSummaries`, `properties` | keys kept, values classified individually |
| anything unrecognised | `<REDACTED>` |

Two rules read the enclosing object rather than the key name. `id` is
masked when the object also carries `portfolioName`, `portfolioType` or
`tradingAllowed`; `value` is masked when it also carries `key`. Pass
`--mask-id` to mask every bare `id` regardless.

Two fields hold maps whose keys are data rather than wire names —
`partialExecutionSummaries` (keyed by order number) and `properties`
(the RFC 9457 extension bag, which carries `messageKey`). Their keys are
kept and each value is classified on its own, so a partial-execution
summary arrives intact and still masked inside, and an error reason
stays readable. String values in those maps are shape-scrubbed rather
than name-matched, because vendor-defined keys give the filter no names
to match on.

Free-text booking fields are masked deliberately: on a SEPA entry that is
exactly where a counterparty's name appears. You lose the booking
narrative and keep amount, date, direction and type.

`tests/test_skill_redactor.py` fails if any model alias is in neither
list, and separately if a map-valued model field is not registered as an
index — so a vendor field added to `_models/` forces a decision instead
of appearing in a transcript or silently erasing a payload. Both lists
live in the skill, not the SDK, so the filter stays standalone.

`instance` is masked whole rather than scrubbed segment by segment: the
request path embeds whatever identifiers the request addressed, and the
filter cannot enumerate which segments those are. `title`, `detail`,
`status`, `type` and `messageKey` still carry the diagnosis.

In plain-text mode — used for captured stderr, for commands such as
`auth 2fa` that print text whatever `-o` says, and for anything else
that is not JSON — the filter has no field names to work from. It
replaces the literal values of `SMARTBROKER_PORTFOLIO` and
`SMARTBROKER_ACCOUNT` wherever they appear, then masks each recognised
shape whole and names it by its shape, since its meaning cannot be known
from the text: IBAN-shaped tokens become `<IBAN>`, UUIDs of either case
`<UUID>`, and runs of eight or more digits `<ACCOUNT_NUMBER>`. One
exemption mirrors the JSON verdict on `iat` and `exp`: a ten-digit epoch
straight after an `iat`, `exp` or `expiry` label — separated from it only
by spaces, a colon or a table rule, on the same line — survives, so the
2FA token's issue and expiry times stay readable. An unlabelled digit run
is still masked, and so is a labelled one inside a JSON string such as a
`properties` value: the exemption is for the 2FA commands' own text. That is much weaker than the JSON path. Prefer `-o json`.

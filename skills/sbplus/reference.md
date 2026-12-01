# sbplus reference

Consult this when `SKILL.md` does not already answer the question. Every
command below is still subject to the one rule: pipe it through
`redact.py`, and send stderr to a file.

## Global options

Set on `sbplus` itself, before the command group.

| Option | Environment variable | Notes |
|---|---|---|
| `-o`, `--output` | `SMARTBROKER_OUTPUT` | `table`, `wide`, `detail`, `json`. Use `json`. |
| `--env` | `SMARTBROKER_ENV` | `sand` or `prod`: where `auth login` logs in. API commands and `auth logout`, `auth refresh` and `auth status` exit 2 when it names another environment than their credential's; `auth status --all`, `auth list` and `auth use` ignore it. With `--auth-base-url`, the authorization server is the one `--auth-base-url` names. |
| `--base-url` | `SMARTBROKER_BASE_URL` | API base URL of the credential `auth login` creates; defaults to the one `--env` names. API commands use it only to pick which cached credential runs, together with `--client-id` or the active credential's client id. `auth status`, `refresh` and `logout` exit 2 on it. |
| `--auth-base-url` | `SMARTBROKER_AUTH_BASE_URL` | Custom authorization server for `auth login`, in place of the one `--env` names. When both are given, the authorization server is the one `--auth-base-url` names. API commands and `auth logout`, `auth refresh` and `auth status` exit 2 when it names another server than their credential's; `auth status --all`, `auth list` and `auth use` ignore it. |
| `--client-id` | `SMARTBROKER_CLIENT_ID` | OAuth2 client id. |
| `--client-secret` | `SMARTBROKER_CLIENT_SECRET` | OAuth2 client secret. Never print it. Only `auth login` (when it authenticates for the credential it names; a still-valid session changes nothing) and `auth refresh --rotate-client-secret` bind it to a credential; every other command that authenticates uses the credential's cached secret and exits 2 when this one differs from it or the credential has none. `auth status`, `auth list` and `auth use` send nothing and ignore it. |
| `--cache-dir` | `SMARTBROKER_CACHE_DIR` | Token cache location. |
| `--timeout` | `SMARTBROKER_TIMEOUT` | Seconds; default 30. |
| `--non-interactive` | `SMARTBROKER_NON_INTERACTIVE` | Fail instead of prompting, and exit 11 instead of opening a browser when the session has ended. An explicit `auth login` still opens one. Set this. |
| `-v` / `-vv` / `-vvv` | `SBP_LOG` | **Never use.** Unscrubbed wire dump to stderr. |

Per-command options with an environment fallback: `--portfolio`
(`SMARTBROKER_PORTFOLIO`), `--account` (`SMARTBROKER_ACCOUNT`),
`--exchange` (`SMARTBROKER_EXCHANGE`), `--page-size`
(`SMARTBROKER_PAGE_SIZE`). Let the environment supply the identifiers.

## Command map

| Command | What it does |
|---|---|
| `auth login` | OAuth2 PKCE browser flow; caches the token. |
| `auth logout [<alias>] [--all]` | End the session on the server with each credential's cached secret, then remove the cached tokens; warns on stderr if the server refuses. |
| `auth status` | Show authentication state (no token values). |
| `auth list` | List cached credentials. |
| `auth use <alias>` | Switch the active credential. |
| `auth refresh [<alias>] [--rotate-client-secret]` | Refresh the bearer token. `--rotate-client-secret` (no environment variable) refreshes with the secret `--client-secret` or `SMARTBROKER_CLIENT_SECRET` gives and binds it once the server accepts it; the operator's step after rotating the secret. |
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
| `orders place --order-data-file <f>` | Place a calculated order. |
| `orders cancel <order_number>` | Cancel an open order. |
| `orders modification properties <order_id>` | What may be changed on this order. |
| `orders modification history <order_id>` | Past modifications. |
| `orders modification calculate` | Price a modification. |
| `orders modification modify` | Apply it. |
| `orders realtime calculate` / `realtime place` | Live-priced order round trip. |
| `tradeability check --isin <isin>` | Whether an instrument can be traded. |
| `cost-report estimate` | Cost estimation for an order. |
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
| 2 | Usage, configuration, authentication or authorization | `sbplus auth login`, or ask for the missing configuration. A bad `--order-data-file` (missing, unreadable, invalid JSON, not a JSON object, or no `orderData`) also exits 2: fix the file so it holds the JSON object the command expects — for `orders place`, the full calculate response. |
| 3 | Not found | The identifier does not exist in this environment. |
| 4 | Validation | The request was malformed; check required options for the order model. |
| 5 | Server error | Vendor-side. Retry once, then report. |
| 6 | Retired in 1.0 | Never returned and never reassigned. |
| 7 | Retries exhausted | Usually a slow sandbox. Raise `--timeout` and retry once. |
| 8 | Network | Connectivity; not something to work around. |
| 9 | Response parse | The API returned an unexpected shape. Report it. |
| 10 | Price query failed | No live price was available — the venue may be shut, or the quote path may have failed. Not a malformed request. Retry later; do not treat it as proof the venue is closed. |
| 11 | Session expired | The login session has ended. Ask the operator to run `sbplus auth logout`, then `sbplus auth login`; logging in alone keeps the old end date. |
| 130 | Interrupted | — |

## When the session ends

Orders are authorised by the login session alone; there is no separate
second-factor step. A session ends at a fixed date that refreshing does not
move.

| Symptom | Cause | Fix |
|---|---|---|
| Exit 11, `Session Expired` | The login session reached its end, or the server ended it | Ask the operator to run `sbplus auth logout`, then `sbplus auth login` |
| One stderr notice naming an end date | The session ends within seven days | Tell the operator; the same logout-then-login renews it |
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

In plain-text mode — used for captured stderr and for anything else
that is not JSON — the filter has no field names to work from. It
replaces the literal values of `SMARTBROKER_PORTFOLIO` and
`SMARTBROKER_ACCOUNT` wherever they appear, then masks each recognised
shape whole and names it by its shape, since its meaning cannot be known
from the text: IBAN-shaped tokens become `<IBAN>`, UUIDs of either case
`<UUID>`, and runs of eight or more digits `<ACCOUNT_NUMBER>`. One
exemption remains for the text output of earlier releases: a ten-digit epoch
straight after an `iat`, `exp` or `expiry` label — separated from it only
by spaces, a colon or a table rule, on the same line — survives, so
issue and expiry times stay readable. An unlabelled digit run
is still masked, and so is a labelled one inside a JSON string such as a
`properties` value: the exemption is for labelled plain text. That is much weaker than the JSON path. Prefer `-o json`.

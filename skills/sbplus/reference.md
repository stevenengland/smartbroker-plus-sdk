# sbplus reference

Consult this when `SKILL.md` does not already answer the question. Every
command below is still subject to the one rule: pipe it through
`redact.py` and send stderr to a file that you never read: report
`sbplus`'s exit code and whether the file is empty, and leave its
contents to the operator. `auth status` and `auth list` print text
whatever `-o` says, so their output goes through `redact.py --text`.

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
| `auth logout [<alias>] [--all]` | End the session on the server with each credential's cached secret, then remove the cached tokens; warns on stderr if the server refuses. A login that records no authorization server is removed locally without a request, and a note on stderr says its server session may still be open. Ending it is the operator's: the login the note names, run in the browser session the old login opened, then `sbplus auth logout`, then a login again. That holds only if the named login reaches the server the old login used, which nothing cached records. |
| `auth status` | Show authentication state (no token values). Prints text: filter it with `redact.py --text`. |
| `auth list` | List cached credentials. Prints text: filter it with `redact.py --text`. |
| `auth use <alias>` | Switch the active credential. |
| `auth refresh [<alias>] [--rotate-client-secret]` | Refresh the bearer token. `--rotate-client-secret` (no environment variable) refreshes with the secret `--client-secret` or `SMARTBROKER_CLIENT_SECRET` gives and binds it once the server accepts it; the operator's step after rotating the secret. When another command updated the credential meanwhile, a refresh without `--rotate-client-secret` exits 0 and says on stderr that the newer tokens were kept, while a rotation replaces them if they are at the same authorization server and otherwise exits 1, saying the new secret was not saved. When a logout ran meanwhile, it exits 2 and names the login to run (with the new secret, after a rotation, which then was not saved). `auth login` reusing the cached secret behaves like a refresh without the flag, but exits 1 and leaves the credential inactive when the newer login is at another authorization server; one given the secret or prompted for it replaces whatever row is there. |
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
| 1 | Unclassified failure | Report the code and ask the operator to inspect the stderr file. |
| 2 | Usage, configuration, authentication or authorization | `sbplus auth login`, or ask for the missing configuration. A bad `--order-data-file` (missing, unreadable, invalid JSON, not a JSON object, or no `orderData`) also exits 2: fix the file so it holds the JSON object the command expects — for `orders place`, the full calculate response. |
| 3 | Not found | The identifier does not exist in this environment. |
| 4 | Validation | The request was malformed; check required options for the order model. |
| 5 | Server error | Vendor-side. Retry once, then report. |
| 6 | Retired in 1.0 | Never returned and never reassigned. |
| 7 | Retries exhausted | Usually a slow sandbox. Raise `--timeout` and retry once. |
| 8 | Network | Connectivity; not something to work around. |
| 9 | Response parse | The API returned an unexpected shape. Report it. |
| 10 | Price query failed | No live price was available — the venue may be shut, or the quote path may have failed. Not a malformed request. Retry later; do not treat it as proof the venue is closed. |
| 11 | Session expired | The login session has ended. Ask the operator to run `sbplus auth logout`, then `sbplus auth login`; logging in alone keeps the old end date. After a failed `auth refresh --rotate-client-secret` the old secret stays bound: the logout runs with `SMARTBROKER_CLIENT_SECRET` unset, and only the login gets the new secret. |
| 130 | Interrupted | — |

The filter has exit codes of its own. `redact.py` exits 0 when it printed
a redacted copy, 64 (`EX_USAGE`) when its own arguments were wrong, and 65
(`EX_DATAERR`) when its input was not JSON and it printed only
`<UNPARSEABLE n bytes>`, including JSON nested more than 64 levels deep. Pass
`--text` only if that input was `auth status` or `auth list` output;
otherwise report the notice. The codes sit outside the
table above on purpose: a pipeline reports the filter's status, not
`sbplus`'s, so the two must not collide. `${PIPESTATUS[0]}` holds
`sbplus`'s own code.

## When the session ends

Orders are authorised by the login session alone; there is no separate
second-factor step. A session ends at a fixed date that refreshing does not
move.

| Symptom | Cause | Fix |
|---|---|---|
| Exit 11, `Session Expired` | The login session reached its end, or the server ended it | Ask the operator to run `sbplus auth logout`, then `sbplus auth login` |
| Exit 2 after an SDK upgrade, and `sbplus auth status` shows `LOGIN REQUIRED` | The credential was logged in with a release that did not store its authorization server, so its cached login is not used | Ask the operator to log in once more with `sbplus auth login` |
| Exit 0, but the stderr file is not empty | Often a notice naming the date the session ends, within seven days | Ask the operator to read the file; the same logout-then-login renews it |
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
| `detail`, `message` (problem-details prose) | `<FREE_TEXT>` |
| `title` that is not a standard HTTP reason phrase | `<FREE_TEXT>` |
| `instance` (problem-details request path) | `<REQUEST_PATH>` |
| `id` on a portfolio-shaped object | `<PORTFOLIO_ID>` |
| `value` on a `key`/`value` detail pair | `<FREE_TEXT>` |
| `id`, `number` on an order | kept |
| `isin`, `exchange`, `units`, prices, fees, `status`, dates, currencies | kept |
| `number`, `tradeDate`, `valueDate` holding digits only; `exanteRequestid` holding a UUID | kept verbatim, never shape-scrubbed |
| a kept string that is a whole decimal (`-?\d+[.,]\d+`), such as a price | kept as is |
| any other kept string | shape-scrubbed: UUID → `<UUID>`, IBAN → `<IBAN>`, eight or more digits → `<ACCOUNT_NUMBER>` |
| a number (integer or float) in a kept field | kept as is, by design: never shape-scrubbed |
| `partialExecutionSummaries` | all-digit keys (order numbers) kept, any other key shape-scrubbed, numbered ` #2`, ` #3` … when it scrubs like an earlier one; each summary classified on its own |
| `properties` (problem-details extension bag) | a string `messageKey` and a `violations` list kept; in each violation an `attribute` kept while it is a dotted path of known wire names (`<REDACTED>` otherwise) and `message` masked as prose; names above masked as anywhere; anything else, at either level or of another type, `<REDACTED>` |
| a key that is not a field name | shape-scrubbed |
| a value with no key (top-level scalar, or member of a top-level array) | `<REDACTED>` |
| anything unrecognised | `<REDACTED>` |

Two rules read the enclosing object rather than the key name. `id` is
masked when the object also carries `portfolioName`, `portfolioType` or
`tradingAllowed`; `value` is masked when it also carries `key`. Pass
`--mask-id` to mask every bare `id` regardless.

`partialExecutionSummaries` is a map keyed by order number, a value
rather than a wire name. Its keys are kept, as `number` is, and each
summary is classified on its own, so it arrives intact and still masked
inside; a key that is not all digits is shape-scrubbed like any other
key that is not a field name, and one that then matches a key already
printed is numbered — `<IBAN>`, `<IBAN> #2` — so no summary overwrites
another. `properties`, the RFC 9457 extension bag,
is keyed by vendor-defined names and judged against a schema of its own,
at the level and of the type the SDK reads: `messageKey` as a string and
`violations` as a list directly in the bag, and `attribute` and `message`
inside each violation. Only they survive, and of those `message` only as
`<FREE_TEXT>` and `attribute` only while it is a path such as
`orderData.models[0].limit` whose every name is a known wire name; `message` or
`attribute` directly in the bag, `violations` inside a violation, or a
list where a string belongs comes back `<REDACTED>` with its key kept. A
name masked anywhere is masked there too, and a name public elsewhere,
such as `name`, earns nothing inside the bag.

Every string the field-name rules keep is shape-scrubbed as well, with
the shapes of plain-text mode below and without its epoch exemption: a
field judged safe can still quote an identifier, and an asset name or a
reason is text the vendor writes. `number`, `exanteRequestid`, `tradeDate` and
`valueDate` are the exceptions, kept verbatim because an agent hands them
back to `orders get`, `orders cancel` and `cost-report estimate` or reads
them as fourteen-digit dates — but only while they have the shape the
vendor gives them: digits only, or a UUID for `exanteRequestid`. Anything
else in them is shape-scrubbed. A string that is entirely a decimal
number with a separator, such as `"12345678.90"`, is not scrubbed either:
prices, amounts and rates arrive as strings, and masking their digits
would hide the quantity. A pure digit string such as `"12345678"`, or
digits inside prose, is still masked. Numbers that arrive as JSON numbers
are not shape-scrubbed at all, by design.

Keys are scrubbed by shape too. A key changes only when it is not a field
name, and such a key's value is `<REDACTED>` anyway, so two keys that
scrub to the same placeholder merge into one entry: the object comes back
with fewer members, but no visible value is lost. A value reached without
any key — a top-level scalar, or a member of a top-level array — has no
field name to be judged by and is masked outright.

Free-text booking fields are masked deliberately: on a SEPA entry that is
exactly where a counterparty's name appears. You lose the booking
narrative and keep amount, date, direction and type.

`tests/skill_redactor/` fails if any model alias is in neither
list, separately if a map-valued model field is registered neither as an
index nor with an allowlist of its own, and again if a string the
captured corpus keeps public comes back changed — so a vendor field
added to `_models/` forces a decision instead of appearing in a
transcript or silently erasing a payload. Both lists
live in the skill, not the SDK, so the filter stays standalone.

`instance` is masked whole rather than scrubbed segment by segment: the
request path embeds whatever identifiers the request addressed, and the
filter cannot enumerate which segments those are. `detail` and a
violation's `message` are masked whole for a like reason: a validation
message can repeat the rejected value, and a holder's name or a
seven-digit account number has no shape to catch. `title` survives only
as a standard HTTP reason phrase. `status`, `type`, `messageKey`, the
title and a violation's `attribute` still carry the diagnosis.

In plain-text mode — `--text`, for `auth status` and `auth list`
output — the filter has no field names to work from. It
replaces the literal values of `SMARTBROKER_PORTFOLIO` and
`SMARTBROKER_ACCOUNT` wherever they appear, then masks each recognised
shape whole and names it by its shape, since its meaning cannot be known
from the text: IBAN-shaped tokens become `<IBAN>`, UUIDs of either case
`<UUID>`, and runs of eight or more digits `<ACCOUNT_NUMBER>`. One
exemption remains for the text output of earlier releases: a ten-digit epoch
straight after an `iat`, `exp` or `expiry` label — separated from it only
by spaces, a colon or a table rule, on the same line — survives, so
issue and expiry times stay readable. An unlabelled digit run
is still masked, and so is a labelled one inside a JSON string such as an
`assetName` value: the exemption is for labelled plain text. That is much weaker than the JSON path. Prefer `-o json`.

When text mode meets text that is not JSON as a whole, it still looks
for JSON objects inside it: each `{` that starts a non-empty object is
judged by field name and printed in its place, redacted, on one line, and
an array is reached through the objects inside it. Everything outside
those objects — bracketed text such as `[404]` included — is scrubbed by
shape only, so a short account number or a name in a sentence passes
through. That is why `--text` stays limited to the uses named above.

Without `--text`, input that is not JSON is refused: the filter prints
only `<UNPARSEABLE n bytes>` and exits 65. Terminal colour codes are
stripped first — seven-bit and the one-character C1 forms alike — and so
is a leading byte-order mark, so JSON that Rich coloured under
`FORCE_COLOR` is still JSON, and several documents back to back are each
redacted in turn. Input that parses as JSON is judged by field name with
or without `--text`.

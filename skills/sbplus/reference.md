# sbplus reference

Consult this when `SKILL.md` does not already answer the question. Every
command below still falls under the one rule. Pipe it through `redact.py`,
and send stderr to a file that you never read. Report the exit code of
`sbplus` and whether the file is empty. Leave the contents of the file to the
operator. `auth status` and `auth list` print text whatever `-o` says. So
their output goes through `redact.py --text`.

## Global options

Set these on `sbplus` itself, before the command group.

| Option | Environment variable | Notes |
|---|---|---|
| `-o`, `--output` | `SMARTBROKER_OUTPUT` | `table`, `wide`, `detail`, `json`. Use `json`. |
| `--env` | `SMARTBROKER_ENV` | `sand` or `prod`. It names where `auth login` logs in. API commands and `auth logout`, `auth refresh` and `auth status` exit 2 when it names another environment than their credential's. `auth status --all`, `auth list` and `auth use` ignore it. With `--auth-base-url`, the authorization server is the one that `--auth-base-url` names. |
| `--base-url` | `SMARTBROKER_BASE_URL` | API base URL of the credential that `auth login` creates. It defaults to the one that `--env` names. API commands use it only to pick which cached credential runs. They use it together with `--client-id` or the client id of the active credential. `auth status`, `refresh` and `logout` exit 2 on it. |
| `--auth-base-url` | `SMARTBROKER_AUTH_BASE_URL` | Custom authorization server for `auth login`, in place of the one that `--env` names. When both are given, the authorization server is the one that `--auth-base-url` names. API commands and `auth logout`, `auth refresh` and `auth status` exit 2 when it names another server than their credential's. `auth status --all`, `auth list` and `auth use` ignore it. |
| `--client-id` | `SMARTBROKER_CLIENT_ID` | OAuth2 client id. |
| `--client-secret` | `SMARTBROKER_CLIENT_SECRET` | OAuth2 client secret. Never print it. Only two commands bind it to a credential. One is `auth login`, when it authenticates for the credential it names. A still-valid session changes nothing. The other is `auth refresh --rotate-client-secret`. Every other command that authenticates uses the cached secret of the credential. It exits 2 when this secret differs from the cached one, or when the credential has none. `auth status`, `auth list` and `auth use` send nothing and ignore it. |
| `--cache-dir` | `SMARTBROKER_CACHE_DIR` | Token cache location. |
| `--timeout` | `SMARTBROKER_TIMEOUT` | Seconds. The default is 30. |
| `--non-interactive` | `SMARTBROKER_NON_INTERACTIVE` | Fail instead of prompting. Exit 11 instead of opening a browser when the session has ended. An explicit `auth login` still opens one. Set this. |
| `-v` / `-vv` / `-vvv` | `SBP_LOG` | **Never use.** Unscrubbed wire dump to stderr. |

These per-command options have an environment fallback: `--portfolio`
(`SMARTBROKER_PORTFOLIO`), `--account` (`SMARTBROKER_ACCOUNT`), `--exchange`
(`SMARTBROKER_EXCHANGE`) and `--page-size` (`SMARTBROKER_PAGE_SIZE`). Let the
environment supply the identifiers.

## Command map

| Command | What it does |
|---|---|
| `auth login` | OAuth2 PKCE browser flow. Caches the token. |
| `auth logout [<alias>] [--all]` | End the session on the server with the cached secret of each credential, then remove the cached tokens. Warns on stderr if the server refuses. A login that records no authorization server is removed locally without a request. A note on stderr says that its server session may still be open. Ending that session is the operator's job. The steps are the login that the note names, run in the browser session that the old login opened, then `sbplus auth logout`, then a login again. That works only if the named login reaches the server that the old login used. Nothing cached records that server. |
| `auth status` | Show authentication state, without token values. Prints text, so filter it with `redact.py --text`. |
| `auth list` | List cached credentials. Prints text, so filter it with `redact.py --text`. |
| `auth use <alias>` | Switch the active credential. |
| `auth refresh [<alias>] [--rotate-client-secret]` | Refresh the bearer token. `--rotate-client-secret` has no environment variable. It refreshes with the secret that `--client-secret` or `SMARTBROKER_CLIENT_SECRET` gives, and binds that secret once the server accepts it. It is the operator's step after rotating the secret. Another command may update the credential meanwhile. Then a refresh without `--rotate-client-secret` exits 0 and says on stderr that the newer tokens were kept. A rotation replaces them if they are at the same authorization server. Otherwise it exits 1 and says that the new secret was not saved. When a logout ran meanwhile, it exits 2 and names the login to run. After a rotation, that login takes the new secret, which then was not saved. An `auth login` that reuses the cached secret behaves like a refresh without the flag. But it exits 1 and leaves the credential inactive when the newer login is at another authorization server. An `auth login` that is given the secret or prompts for it replaces whatever row is there. |
| `health check` | Probe API reachability. |
| `profile account-numbers` | Account numbers for the authenticated profile. |
| `portfolios list` | All portfolios. |
| `portfolios get --portfolio <id>` | One portfolio. |
| `positions list` | Positions in a portfolio. |
| `positions get <isin>` | One position. |
| `positions for-account --account <n>` | Positions scoped to one account. |
| `orders list` | Orders. Filter with `--state open\|executed\|all`, and by date, ISIN, exchange and paging. |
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

Quote each token so that the shell does not eat the operator:
`sbplus orders search 'status=OPEN' 'units>=10'`.

### Order models

The models are `market`, `limit`, `stop_market`, `stop_limit`,
`trailing_stop_loss` and OCO. `limit` requires `--limit`. The stop variants
require `--stop-limit`. `trailing_stop_loss` requires `--trailing-stop` with
`--trailing-stop-type` (`absolute` or `percentage`).

## Exit codes

| Code | Meaning | What to do |
|---|---|---|
| 0 | Success | Nothing. |
| 1 | Unclassified failure | Report the code and ask the operator to inspect the stderr file. |
| 2 | Usage, configuration, authentication or authorization | `sbplus auth login`, or ask for the missing configuration. A bad `--order-data-file` also exits 2. The file may be missing, unreadable, invalid JSON, not a JSON object, or without `orderData`. Fix the file so that it holds the JSON object the command expects. For `orders place`, that is the full calculate response. |
| 3 | Not found | The identifier does not exist in this environment. |
| 4 | Validation | The request was malformed. Check the required options for the order model. |
| 5 | Server error | Vendor-side. Retry once, then report. |
| 6 | Retired in 1.0 | Never returned and never reassigned. |
| 7 | Retries exhausted | Usually a slow sandbox. Raise `--timeout` and retry once. |
| 8 | Network | Connectivity. It is nothing to work around. |
| 9 | Response parse | The API returned an unexpected shape. Report it. |
| 10 | Price query failed | No live price was available. The venue may be shut, or the quote path may have failed. It is no malformed request. Retry later. Do not treat it as proof that the venue is closed. |
| 11 | Session expired | The login session has ended. Ask the operator to run `sbplus auth logout`, then `sbplus auth login`. Logging in alone keeps the old end date. After a failed `auth refresh --rotate-client-secret`, the old secret stays bound. The logout then runs with `SMARTBROKER_CLIENT_SECRET` unset, and only the login gets the new secret. |
| 130 | Interrupted | Nothing. |

The filter has exit codes of its own. `redact.py` exits 0 when it printed a
redacted copy. It exits 64 (`EX_USAGE`) when its own arguments were wrong. It
exits 65 (`EX_DATAERR`) when its input was not JSON and it printed only
`<UNPARSEABLE n bytes>`. That includes JSON nested more than 64 levels deep.
Pass `--text` only if that input was `auth status` or `auth list` output.
Otherwise report the notice. The codes sit outside the table above on
purpose. A pipeline reports the status of the filter and not the code of
`sbplus`, so the two must not collide. `${PIPESTATUS[0]}` holds the exit code
of `sbplus` itself.

## When the session ends

Orders are authorised by the login session alone. There is no separate
second-factor step. A session ends at a fixed date that refreshing does not
move.

| Symptom | Cause | Fix |
|---|---|---|
| Exit 11, `Session Expired` | The login session reached its end, or the server ended it | Ask the operator to run `sbplus auth logout`, then `sbplus auth login` |
| Exit 2 after an SDK upgrade, and `sbplus auth status` shows `LOGIN REQUIRED` | The credential was logged in with a release that did not store its authorization server, so its cached login is not used | Ask the operator to log in once more with `sbplus auth login` |
| Exit 0, but the stderr file is not empty | Often a notice that names the date the session ends, within seven days | Ask the operator to read the file. The same logout, then login, renews the session. |
| Browser hangs on `127.0.0.1:8765/callback` (sand) or `127.0.0.1:9442/reachme` (prod), then `Authorization timed out` | Login opened a browser. The callback port is not reaching the listener. | Hand this back to the operator. It is a port-forwarding problem on their machine. |

Anything that involves a browser is the operator's to run, not yours.

## Masked and kept fields

The filter is an allowlist. `PUBLIC_FIELDS` in `redact.py` lists every wire
name that the SDK models are known to emit and that is judged safe.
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
| `bookingText`, `comment1` to `comment4` | `<FREE_TEXT>` |
| `detail`, `message` (problem-details prose) | `<FREE_TEXT>` |
| `title` that is not a standard HTTP reason phrase | `<FREE_TEXT>` |
| `instance` (problem-details request path) | `<REQUEST_PATH>` |
| `id` on a portfolio-shaped object | `<PORTFOLIO_ID>` |
| `value` on a `key`/`value` detail pair | `<FREE_TEXT>` |
| `id`, `number` on an order | kept |
| `isin`, `exchange`, `units`, prices, fees, `status`, dates, currencies | kept |
| `number`, `tradeDate` and `valueDate` holding digits only, and `exanteRequestid` holding a UUID | kept verbatim, never shape-scrubbed |
| a kept string that is a whole decimal (`-?\d+[.,]\d+`), such as a price | kept as is |
| any other kept string | shape-scrubbed: UUID → `<UUID>`, IBAN → `<IBAN>`, eight or more digits → `<ACCOUNT_NUMBER>` |
| a number (integer or float) in a kept field | kept as is, by design. Never shape-scrubbed. |
| `partialExecutionSummaries` | All-digit keys (order numbers) kept. Any other key shape-scrubbed, and numbered ` #2`, ` #3` … when it scrubs like an earlier one. Each summary classified on its own. |
| `properties` (problem-details extension bag) | A string `messageKey` and a `violations` list kept. In each violation, an `attribute` kept while it is a dotted path of known wire names (`<REDACTED>` otherwise), and `message` masked as prose. Names above masked as anywhere. Anything else, at either level or of another type, `<REDACTED>`. |
| a key that is not a field name | shape-scrubbed |
| a value with no key (top-level scalar, or member of a top-level array) | `<REDACTED>` |
| anything unrecognised | `<REDACTED>` |

Two rules read the enclosing object instead of the key name. `id` is masked
when the object also carries `portfolioName`, `portfolioType` or
`tradingAllowed`. `value` is masked when the object also carries `key`. Pass
`--mask-id` to mask every bare `id` regardless.

`partialExecutionSummaries` is a map keyed by order number, which is a value
and not a wire name. Its keys are kept, as `number` is. Each summary is
classified on its own, so it arrives intact and still masked inside. A key
that is not all digits is scrubbed by shape, like any other key that is not a
field name. If it then matches a key already printed, it is numbered
(`<IBAN>`, `<IBAN> #2`), so no summary overwrites another.

`properties` is the RFC 9457 extension bag. It is keyed by names that the
vendor defines. It is judged against a schema of its own, at the level and of
the type that the SDK reads. `messageKey` as a string and `violations` as a
list sit directly in the bag. `attribute` and `message` sit inside each
violation. Only these survive. Of those, `message` survives only as
`<FREE_TEXT>`. `attribute` survives only while it is a path such as
`orderData.models[0].limit` whose every name is a known wire name. Some
members come back `<REDACTED>` with their key kept: `message` or `attribute`
directly in the bag, `violations` inside a violation, or a list where a
string belongs. A name masked anywhere is masked there too. A name that is
public elsewhere, such as `name`, earns nothing inside the bag.

Every string that the field-name rules keep is scrubbed by shape as well. The
shapes are those of plain-text mode below, without its epoch exemption. A
field judged safe can still quote an identifier. An asset name or a reason is
text that the vendor writes. `number`, `exanteRequestid`, `tradeDate` and
`valueDate` are the exceptions. They are kept verbatim, because an agent
hands them back to `orders get`, `orders cancel` and `cost-report estimate`,
or reads them as fourteen-digit dates. They are kept verbatim only while they
have the shape that the vendor gives them: digits only, or a UUID for
`exanteRequestid`. Anything else in them is scrubbed by shape.

A string that is entirely a decimal number with a separator, such as
`"12345678.90"`, is not scrubbed either. Prices, amounts and rates arrive as
strings, and masking their digits would hide the quantity. A pure digit
string such as `"12345678"`, or digits inside prose, is still masked. Numbers
that arrive as JSON numbers are not scrubbed by shape at all, by design.

Keys are scrubbed by shape too. A key changes only when it is not a field
name. The value of such a key is `<REDACTED>` anyway. So two keys that scrub
to the same placeholder merge into one entry. The object comes back with
fewer members, but no visible value is lost. A value reached without any key
has no field name to be judged by, and is masked outright. That is a
top-level scalar, or a member of a top-level array.

Free-text booking fields are masked on purpose. On a SEPA entry, that is
exactly where the name of a counterparty appears. You lose the booking
narrative and keep amount, date, direction and type.

`tests/skill_redactor/` fails in three cases. It fails if any model alias is
in neither list. It fails separately if a map-valued model field is
registered neither as an index nor with an allowlist of its own. It fails
again if a string that the captured corpus keeps public comes back changed.
So a vendor field added to `_models/` forces a decision. It does not appear
in a transcript, and it does not silently erase a payload. Both lists live in
the skill and not in the SDK, so the filter stays standalone.

`instance` is masked whole and not scrubbed segment by segment. The request
path embeds whatever identifiers the request addressed. The filter cannot
list which segments those are. `detail` and the `message` of a violation are
masked whole for a similar reason. A validation message can repeat the
rejected value. A holder's name or a seven-digit account number has no shape
to catch. `title` survives only as a standard HTTP reason phrase. `status`,
`type`, `messageKey`, the title and the `attribute` of a violation still
carry the diagnosis.

In plain-text mode, the filter has no field names to work from. That mode is
`--text`, for `auth status` and `auth list` output. First, the filter
replaces the literal values of `SMARTBROKER_PORTFOLIO` and
`SMARTBROKER_ACCOUNT` wherever they appear. Then it masks each recognised
shape whole. It names each one by its shape, since its meaning cannot be
known from the text. IBAN-shaped tokens become `<IBAN>`. UUIDs of either case
become `<UUID>`. Runs of eight or more digits become `<ACCOUNT_NUMBER>`.

One exemption remains for the text output of earlier releases. A ten-digit
epoch survives when it comes straight after an `iat`, `exp` or `expiry`
label, on the same line. Only spaces, a colon or a table rule may separate
it from the label. So issue and expiry times stay readable. An unlabelled
digit run is still masked. So is a labelled one inside a JSON string, such as
an `assetName` value. The exemption is for labelled plain text. That is much
weaker than the JSON path. Prefer `-o json`.

When text mode meets text that is not JSON as a whole, it still looks for
JSON objects inside it. Each `{` that starts a non-empty object is judged by
field name. The object is printed in its place, redacted, on one line. An
array is reached through the objects inside it. Everything outside those
objects is scrubbed by shape only, bracketed text such as `[404]` included.
So a short account number or a name in a sentence passes through. That is
why `--text` stays limited to the uses named above.

Without `--text`, input that is not JSON is refused. The filter prints only
`<UNPARSEABLE n bytes>` and exits 65. Terminal colour codes are stripped
first, the seven-bit and the one-character C1 forms alike. A leading
byte-order mark is stripped too. So JSON that Rich coloured under
`FORCE_COLOR` is still JSON. Several documents back to back are each redacted
in turn. Input that parses as JSON is judged by field name, with or without
`--text`.

---
name: sbplus
description: Drive the Smartbroker+ brokerage API through the sbplus CLI — portfolios, positions, orders, order modification — without leaking account numbers, IBANs, portfolio ids or holder names into the transcript. Use for any Smartbroker+ or sbplus task, in the sandbox or in production.
---

# sbplus

`sbplus` is the CLI of the Smartbroker+ Python SDK. It wraps a real
brokerage account: portfolios, positions, orders, cost estimates and the
login session that authorises anything which moves money.

Its responses carry account numbers, IBANs, portfolio ids and the account
holder's name. Everything you print lands in a conversation transcript,
which is stored and may be reviewed later. So the CLI is never called
bare.

## The one rule

Every `sbplus` invocation goes through the redaction filter shipped next
to this file:

```bash
sbplus -o json portfolios list 2>/tmp/sbplus.err | python3 "$SKILL/redact.py"
```

There is no recovery from getting this wrong. A bare invocation has
already put the raw values in front of you by the time you notice, and
you cannot unsee them into the transcript.

Resolve `$SKILL` once at the start of the session and write the absolute
path literally into every command afterwards — each shell call starts
fresh, so an exported variable will not survive:

```bash
ls -d "$HOME"/.claude/skills/sbplus .claude/skills/sbplus 2>/dev/null | head -1
```

## Four traps

**1. stdout is not the only channel.** `sbplus` writes errors, warnings
and progress to stderr, and its error messages quote the identifier that
failed — `No portfolio with id … found.` Redirect stderr to a file. When
the exit code is non-zero, read that file back *through* the filter,
which scrubs plain text as well as JSON:

```bash
python3 "$SKILL/redact.py" < /tmp/sbplus.err
```

**2. Verbose mode cannot be filtered.** `-v`, `-vv`, `-vvv` and the
`SBP_LOG` environment variable dump full request and response bodies with
no field-level scrubbing, straight to stderr. Never use them. If a
maintainer needs a wire trace, say so and let them run it themselves.

**3. Identifiers are supplied to you, never read by you.** `--portfolio`
and `--account` fall back to `SMARTBROKER_PORTFOLIO` and
`SMARTBROKER_ACCOUNT`, which the operator exports in their shell profile.
Use the commands without those flags and the right account is already
selected. If they are not set, ask the operator to export them — do not
go fishing for an id in `portfolios list` output.

**4. Production is not the sandbox.** Check which one you are on before
anything else. Read-only commands are fine either way; anything that
places, modifies or cancels an order against `prod` needs the operator to
say so explicitly, in this session, for this order.

```bash
sbplus auth status 2>/tmp/sbplus.err | python3 "$SKILL/redact.py"
```

## Orientation

**Environments.** `sbplus auth login --env sand` (or `--env prod`) picks
the environment a credential logs in to. Every other command runs as its
credential, at that credential's own API and authorization server; an API
command, `auth logout`, `auth refresh` or `auth status` exits 2 when
`--env`, `--auth-base-url` or their variables name another.
`auth status --all`, `auth list` and `auth use` ignore them.

**Credentials.** `sbplus auth login` runs a browser PKCE flow and caches
the token. `sbplus auth list` shows the cached credentials, and
`sbplus auth use <alias>` switches the active one. `sbplus auth status`
reports state, never token values, and shows when the login session
ends. Tokens live in a cache directory, not in the environment — you
never handle one directly.

**Session end.** A login session ends at a fixed date that refreshing
does not move. In its last seven days every command prints one notice
to stderr; once it has ended, commands exit 11. Both are the operator's
cue to run `sbplus auth logout`, then `sbplus auth login` — a browser
flow, so not yours to run. Placing, modifying and cancelling orders need
nothing beyond that session; there is no separate second-factor step.

**Output.** `-o json` is what you want; the filter parses JSON exactly,
where the text fallback can only guess by shape. `sbplus` already selects
JSON when stdout is not a TTY — which is always, for you — but pass it
explicitly so the intent is on the record.

## Recipes

Each of these assumes `SMARTBROKER_PORTFOLIO` is exported. Replace
`$SKILL` with the absolute path you resolved above.

```bash
# Is the API up and am I authenticated?
sbplus health check 2>/tmp/sbplus.err | python3 "$SKILL/redact.py"
sbplus auth status 2>/tmp/sbplus.err | python3 "$SKILL/redact.py"

# What is in the portfolio?
sbplus -o json positions list 2>/tmp/sbplus.err | python3 "$SKILL/redact.py"

# Open orders, and one order by number
sbplus -o json orders list --state open 2>/tmp/sbplus.err | python3 "$SKILL/redact.py"
sbplus -o json orders get ORD0001 2>/tmp/sbplus.err | python3 "$SKILL/redact.py"

# Search: key<op>value tokens, ANDed. Operators = ~ >= <=
# Keys: id, number, isin, asset_name, exchange, status, direction, model,
#       units, creation_date_time
sbplus -o json orders search 'status=OPEN' 'isin~DE000' 2>/tmp/sbplus.err \
  | python3 "$SKILL/redact.py"

# Can this instrument be traded here?
sbplus -o json tradeability check --isin DE0007100000 2>/tmp/sbplus.err \
  | python3 "$SKILL/redact.py"
```

Placing an order is a round trip. `calculate` returns the priced order,
and `place` consumes that response verbatim from a file:

```bash
sbplus -o json orders calculate \
  --isin DE0007100000 --exchange GAT --direction buy --units 1 \
  --model limit --limit 40.00 \
  > /tmp/calc.json 2>/tmp/sbplus.err

python3 "$SKILL/redact.py" < /tmp/calc.json     # inspect the redacted copy
sbplus orders place --order-data-file /tmp/calc.json --yes \
  2>/tmp/sbplus.err | python3 "$SKILL/redact.py"
```

Note the shape: the *unredacted* calculate response stays in a file,
because `place` needs it byte-for-byte. Only the redacted copy is ever
printed. Delete `/tmp/calc.json` when the round trip is done.

Cancelling takes the order number:

```bash
sbplus orders cancel ORD0001 2>/tmp/sbplus.err | python3 "$SKILL/redact.py"
```

## What the filter masks

**It fails closed.** Every field carries an explicit verdict: masked, or
listed as safe. Anything the filter has never heard of comes back as
`<REDACTED>` — so a field the API grows after this skill was installed is
hidden by default rather than printed by default.

Masked: account numbers of every spelling (`accountNumber`,
`custodyAccountNumber`, `customerNumber`, `counterPartyAccountNumber`,
…), `iban`, every name field including `accountName` and `portfolioName`,
`accountId` / `customerId` / `profileId` / `deviceId`, the OAuth token
fields, free-text booking fields (`bookingText`, `comment1`–`4`)
because that is where a counterparty's name lands on a bank statement,
and an error body's `instance` (`<REQUEST_PATH>`) because the request
path embeds the identifiers it addressed — `title`, `detail` and
`messageKey` still tell you what went wrong.

Kept, because you need them to act and they identify nobody: order `id`
and `number`, `isin`, `exchange`, `units`, prices, fees, `status`, dates,
currencies, tradeability flags.

Two fields are decided by context rather than by name. A bare `id` is an
order's handle on an order but a portfolio's primary key on a portfolio,
so it is masked only when the object also carries `portfolioName`,
`portfolioType` or `tradingAllowed`. A `value` is a price on a quote but
free text on a key/value detail pair, so it is masked only when the
object also carries `key`. Pass `--mask-id` if you are looking at
something unfamiliar and want the stricter reading.

Two fields hold maps keyed by data rather than by field names —
`partialExecutionSummaries` and the `properties` error bag — so their
keys survive and each value is judged on its own. That is why a rejected
order still tells you `messageKey`.

If a field you expected comes back `<REDACTED>`, that is the filter
working, not breaking. Say so and ask the operator rather than reaching
for `--no-` anything.

One weakness to respect: the plain-text path — used for captured
stderr and for commands that print text whatever `-o` says — matches
by shape, not by field name, so it is far weaker than the JSON path. It masks a recognised shape whole and names the
shape rather than guessing its meaning: any UUID becomes `<UUID>`, an
IBAN `<IBAN>`, and a run of eight or more digits `<ACCOUNT_NUMBER>` —
unless it is a ten-digit epoch straight after an `iat`, `exp` or
`expiry` label. Prefer `-o json` whenever there is a choice.

Never quote a masked value in prose even if you somehow saw one, and
never write one into a file, commit message or issue.

See `reference.md` for the full command map, the exit-code table and what
to do when the session ends. Exit code 6 is retired in 1.0 and never
reassigned.

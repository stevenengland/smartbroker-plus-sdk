---
name: sbplus
description: Drive the Smartbroker+ brokerage API through the sbplus CLI, for portfolios, positions, orders and order modification. Do so without leaking account numbers, IBANs, portfolio ids or holder names into the transcript. Use for any Smartbroker+ or sbplus task, in the sandbox or in production.
---

# sbplus

`sbplus` is the CLI of the Smartbroker+ Python SDK. It wraps a real brokerage
account. That means portfolios, positions, orders, cost estimates, and the
login session that authorises anything which moves money.

Its responses carry account numbers, IBANs, portfolio ids and the name of the
account holder. Everything you print lands in a conversation transcript. That
transcript is stored and may be reviewed later. So the CLI is never called
bare.

## The one rule

Every `sbplus` invocation goes through the redaction filter that ships next to
this file:

```bash
sbplus -o json portfolios list 2>/tmp/sbplus.err | python3 "$SKILL/redact.py"
```

There is no recovery from getting this wrong. By the time you notice a bare
invocation, it has already put the raw values in front of you. You cannot
take them back out of the transcript.

The filter reads JSON. It refuses anything else, such as a stray line before
the JSON or text piped in by mistake. Then it prints only
`<UNPARSEABLE n bytes>` and exits 65. None of the input reaches you.

One thing is text by design: `auth status` and `auth list` print text
whatever `-o` says. Pass `--text` for their output, and only for it. In text
mode, a JSON object inside the text is still judged by field name. The text
around it is only scrubbed by shape. A seven-digit account number or a name
in a sentence passes through. So an unparseable notice from a JSON command is
no cue to add `--text`. It is never a cue to run the command without the
filter. Report the notice to the operator, with what you ran.

Resolve `$SKILL` once at the start of the session. Then write the absolute
path literally into every later command. Each shell call starts fresh, so an
exported variable does not survive:

```bash
ls -d "$HOME"/.claude/skills/sbplus .claude/skills/sbplus 2>/dev/null | head -1
```

## Four traps

### 1. stdout is not the only channel

`sbplus` writes errors, warnings and progress to stderr. Its error messages
quote the identifier that failed, as in `No portfolio with id … found.`
Redirect stderr to a file and never read it, not even through the filter. Its
messages are built from the vendor's own prose. Once a holder's name or a
short account number sits in a sentence, no shape tells it apart from
ordinary text. Report the exit code instead, and whether the file is empty.
When it is not empty, ask the operator to inspect it. Run this in the same
shell call, straight after the command:

```bash
echo "exit ${PIPESTATUS[0]}"; test -s /tmp/sbplus.err && echo "stderr not empty"
```

`reference.md` maps the exit code to what went wrong.

The exit status of a pipeline is the status of the filter. It is not the
code of `sbplus`. The filter returns 0 when it printed a redacted copy, 64
when its own arguments were wrong, and 65 when it refused input that is not
JSON. `${PIPESTATUS[0]}` holds the exit code of `sbplus` itself.

### 2. Verbose mode cannot be filtered

`-v`, `-vv`, `-vvv` and the `SBP_LOG` environment variable dump full request
and response bodies straight to stderr. They apply no field-level scrubbing.
Never use them. If a maintainer needs a wire trace, say so and let them run
it themselves.

### 3. Identifiers are supplied to you, never read by you

`--portfolio` and `--account` fall back to `SMARTBROKER_PORTFOLIO` and
`SMARTBROKER_ACCOUNT`. The operator exports those in their shell profile. Use
the commands without those flags, and the right account is already selected.
If the variables are not set, ask the operator to export them. Do not go
fishing for an id in `portfolios list` output.

### 4. Production is not the sandbox

Check which one you are on before anything else. Read-only commands are fine
on either. Anything that places, modifies or cancels an order against `prod`
needs the operator to say so explicitly, in this session and for this order.

```bash
sbplus auth status 2>/tmp/sbplus.err | python3 "$SKILL/redact.py" --text
```

## Orientation

### Environments

`sbplus auth login --env sand` (or `--env prod`) picks the environment that a
credential logs in to. Every other command runs as its credential, at the API
and authorization server of that credential. An API command, `auth logout`,
`auth refresh` or `auth status` exits 2 when `--env`, `--auth-base-url` or
their variables name another. `auth status --all`, `auth list` and `auth use`
ignore them.

### Credentials

`sbplus auth login` runs a browser PKCE flow and caches the token.
`sbplus auth list` shows the cached credentials. `sbplus auth use <alias>`
switches the active one. `sbplus auth status` reports state, never token
values, and shows when the login session ends. Tokens live in a cache
directory and not in the environment. You never handle one directly.

An `auth refresh` or `auth login` can overlap another command. It exits 0
with a note on stderr when the newer tokens of that command were kept. It
exits 1 when the newer login is at another authorization server, or when a
secret rotation could not save its new secret. It exits 2 when a logout ran
meanwhile. Hand those to the operator, who logs in again.

A stderr warning that the filesystem of the token cache does not support file
locks is the operator's too. Concurrent commands may then drop each other's
tokens.

After an SDK upgrade, a credential may have been logged in with a release that
did not store its authorization server. Such a credential makes every command
that authenticates exit 2. `sbplus auth status` shows it as `LOGIN REQUIRED`.
Ask the operator to log it in once more with `sbplus auth login`. That is a
browser flow, so it is not yours to run.

### Session end

A login session ends at a fixed date. Refreshing does not move it. In its
last seven days, every command prints one notice to stderr. So a command that
exits 0 with a non-empty stderr file is worth handing to the operator. Once
the session has ended, commands exit 11. Both are the operator's cue to run
`sbplus auth logout`, then `sbplus auth login`. That is a browser flow, so it
is not yours to run.

When the 11 came from `sbplus auth refresh --rotate-client-secret`, the old
secret stays bound. The operator logs out with `SMARTBROKER_CLIENT_SECRET`
unset, and gives the new secret only to the login.

Placing, modifying and cancelling orders need nothing beyond that session.
There is no separate second-factor step.

### Output

`-o json` is what you want. The filter parses JSON exactly, while `--text`
can only guess by shape. `sbplus` already selects JSON when stdout is not a
TTY, which for you is always the case. Pass it explicitly anyway, so that the
intent is on the record.

## Recipes

Each of these assumes that `SMARTBROKER_PORTFOLIO` is exported. Replace
`$SKILL` with the absolute path you resolved above.

```bash
# Is the API up and am I authenticated?
sbplus health check 2>/tmp/sbplus.err | python3 "$SKILL/redact.py"
sbplus auth status 2>/tmp/sbplus.err | python3 "$SKILL/redact.py" --text

# What is in the portfolio?
sbplus -o json positions list 2>/tmp/sbplus.err | python3 "$SKILL/redact.py"

# Open orders, and one order by number
sbplus -o json orders list --state open 2>/tmp/sbplus.err | python3 "$SKILL/redact.py"
sbplus -o json orders get ORD0001 2>/tmp/sbplus.err | python3 "$SKILL/redact.py"

# Search with key<op>value tokens, combined with AND. Operators: = ~ >= <=
# Keys: id, number, isin, asset_name, exchange, status, direction, model,
#       units, creation_date_time
sbplus -o json orders search 'status=OPEN' 'isin~DE000' 2>/tmp/sbplus.err \
  | python3 "$SKILL/redact.py"

# Can this instrument be traded here?
sbplus -o json tradeability check --isin DE0007100000 2>/tmp/sbplus.err \
  | python3 "$SKILL/redact.py"
```

Placing an order is a round trip. `calculate` returns the priced order.
`place` reads that response, unchanged, from a file:

```bash
sbplus -o json orders calculate \
  --isin DE0007100000 --exchange GAT --direction buy --units 1 \
  --model limit --limit 40.00 \
  > /tmp/calc.json 2>/tmp/sbplus.err

python3 "$SKILL/redact.py" < /tmp/calc.json     # inspect the redacted copy
sbplus orders place --order-data-file /tmp/calc.json --yes \
  2>/tmp/sbplus.err | python3 "$SKILL/redact.py"
```

Note the shape. The *unredacted* calculate response stays in a file, because
`place` needs it byte for byte. Only the redacted copy is ever printed.
Delete `/tmp/calc.json` when the round trip is done.

Cancelling takes the order number:

```bash
sbplus orders cancel ORD0001 2>/tmp/sbplus.err | python3 "$SKILL/redact.py"
```

## What the filter masks

**It fails closed.** It refuses input that it cannot read as JSON, and does
not guess at it. It prints `<UNPARSEABLE n bytes>` and exits 65, unless you
passed `--text`. JSON is judged field by field. That holds for one document
or several back to back, terminal colour codes and all. Every field carries
an explicit verdict: masked, or listed as safe. Anything the filter has never
heard of comes back as `<REDACTED>`. So a field that the API adds after this
skill was installed is hidden by default. It is not printed by default.

These are masked:

- account numbers of every spelling (`accountNumber`, `custodyAccountNumber`,
  `customerNumber`, `counterPartyAccountNumber`, …)
- `iban`
- every name field, including `accountName` and `portfolioName`
- `accountId`, `customerId`, `profileId` and `deviceId`
- the OAuth token fields
- free-text booking fields (`bookingText`, `comment1` to `comment4`), because
  that is where the name of a counterparty lands on a bank statement
- the `instance` of an error body (`<REQUEST_PATH>`), because the request path
  embeds the identifiers it addressed
- the prose of an error body, which is `detail` and the `message` of a
  violation (`<FREE_TEXT>`). A validation message can repeat the rejected
  value, or a name or a short account number that no shape catches.

`status`, `messageKey`, a `title` that is a standard HTTP reason phrase and
the `attribute` of a violation still tell you what went wrong. Any other
title is `<FREE_TEXT>`.

These are kept, because you need them to act and they identify nobody: order
`id` and `number`, `isin`, `exchange`, `units`, prices, fees, `status`,
dates, currencies and tradeability flags. Every kept string is still scrubbed
by shape. So a UUID, an IBAN or a run of eight or more digits quoted in a
kept string comes back as `<UUID>`, `<IBAN>` or `<ACCOUNT_NUMBER>`. A string
that is a whole decimal, such as a price, is left alone.

Four fields are kept verbatim, because you hand them back to a command or
read them as dates. They are the `number` of an order, the `exanteRequestid`
that `cost-report estimate` takes, `tradeDate` and `valueDate`. Each is kept
verbatim only while it has the vendor's shape. That shape is digits, or a
UUID for the request id. Otherwise it is scrubbed by shape.

Two fields are decided by context and not by name. On an order, a bare `id`
is the handle of the order. On a portfolio, it is the primary key of the
portfolio. So it is masked only when the object also carries
`portfolioName`, `portfolioType` or `tradingAllowed`. On a quote, a `value`
is a price. On a key/value detail pair, it is free text. So it is masked only
when the object also carries `key`. Pass `--mask-id` if you are looking at
something unfamiliar and want the stricter reading.

`partialExecutionSummaries` is a map keyed by order number. So its all-digit
keys survive, and each summary is judged on its own. Other keys are scrubbed
by shape. Two keys that scrub alike are numbered apart (`<IBAN>`,
`<IBAN> #2`).

The `properties` error bag is judged by member name against a schema of its
own. A string `messageKey` and a `violations` list survive. Inside each
violation, two members survive. One is an `attribute` that is a dotted path
of known wire names. Any other `attribute` is `<REDACTED>`. The other is a
`message`, masked as prose. A name masked anywhere is masked there too.
Anything else comes back `<REDACTED>`: another member, a member at the wrong
level, or an allowed name that holds something other than its type. That is
why a rejected order still tells you `messageKey` and which attribute was
wrong.

A key that is not a field name is scrubbed by shape, like a value. A value
with no key at all comes back `<REDACTED>`, because there is no field name to
judge it by. That is a bare string at the top, or a top-level array of them.

If a field you expected comes back `<REDACTED>`, the filter is working. It is
not broken. Say so and ask the operator. Do not reach for `--no-` anything.

One weakness to respect is the plain-text path. That is `--text`, for
`auth status` and `auth list` output. It matches by shape and not by field
name, so it is far weaker than the JSON path. It masks a recognised shape
whole, and names the shape instead of guessing its meaning. Any UUID becomes
`<UUID>`, an IBAN `<IBAN>`, and a run of eight or more digits
`<ACCOUNT_NUMBER>`. The exception is a ten-digit epoch straight after an
`iat`, `exp` or `expiry` label. Prefer `-o json` whenever there is a choice.
`--text` never weakens JSON. Input that parses is still judged by field name.
So is each JSON object found inside text, which is printed on one line in its
place.

Never quote a masked value in prose, even if you somehow saw one. Never write
one into a file, commit message or issue.

See `reference.md` for the full command map, the exit-code table and what to
do when the session ends. Exit code 6 is retired in 1.0 and never reassigned.

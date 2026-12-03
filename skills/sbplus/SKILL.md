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

The filter reads JSON. Anything else — a stray line before the JSON, or
text piped in by mistake — is refused: it prints only
`<UNPARSEABLE n bytes>`, exits 65, and none of the input reaches you.
One thing is text by design: `auth status` and `auth list`, which print
text whatever `-o` says. Pass `--text` for their output, and only for
it. In text mode a JSON object inside the text is still
judged by field name, but the text around it is only scrubbed by shape: a
seven-digit account number or a name in a sentence passes through. An
unparseable notice from a JSON command is therefore not a cue to add
`--text`, and never one to run the command without the filter: report the
notice to the operator, with what you ran.

Resolve `$SKILL` once at the start of the session and write the absolute
path literally into every command afterwards — each shell call starts
fresh, so an exported variable will not survive:

```bash
ls -d "$HOME"/.claude/skills/sbplus .claude/skills/sbplus 2>/dev/null | head -1
```

## Four traps

**1. stdout is not the only channel.** `sbplus` writes errors, warnings
and progress to stderr, and its error messages quote the identifier that
failed — `No portfolio with id … found.` Redirect stderr to a file and
never read it, not even through the filter: its messages are built from
the vendor's own prose, and once a holder's name or a short account
number sits in a sentence, no shape tells it apart from ordinary text.
Report the exit code instead, and whether the file is empty; when it is
not, ask the operator to inspect it. In the same shell call, straight
after the command:

```bash
echo "exit ${PIPESTATUS[0]}"; test -s /tmp/sbplus.err && echo "stderr not empty"
```

`reference.md` maps the exit code to what went wrong.

A pipeline's exit status is the filter's, not `sbplus`'s: 0 when it
printed a redacted copy, 64 when its own arguments were wrong, 65 when it
refused input that is not JSON.
`${PIPESTATUS[0]}` holds `sbplus`'s own code.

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
sbplus auth status 2>/tmp/sbplus.err | python3 "$SKILL/redact.py" --text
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
never handle one directly. An `auth refresh` or `auth login` that overlaps
another command exits 0 with a stderr note when that command's newer
tokens were kept. It exits 1 when the newer login is at another
authorization server, or when a secret rotation could not save its new
secret, and 2 when a logout ran meanwhile: hand those to the operator,
who logs in again. A stderr warning that the token cache's
filesystem does not support file locks is the operator's too: concurrent
commands may then drop one another's tokens. After an SDK upgrade, a
credential logged in with a release that did not store its authorization
server makes every command that authenticates exit 2, and
`sbplus auth status` shows it as `LOGIN REQUIRED`: ask the operator to log
it in once more with `sbplus auth login` — a browser flow, so not yours to
run.

**Session end.** A login session ends at a fixed date that refreshing
does not move. In its last seven days every command prints one notice
to stderr, so a command that exits 0 with a non-empty stderr file is
worth handing to the operator; once it has ended, commands exit 11. Both are the operator's
cue to run `sbplus auth logout`, then `sbplus auth login` — a browser
flow, so not yours to run. When the 11 came from
`sbplus auth refresh --rotate-client-secret`, the old secret stays bound:
the operator logs out with `SMARTBROKER_CLIENT_SECRET` unset and gives the
new secret only to the login. Placing, modifying and cancelling orders need
nothing beyond that session; there is no separate second-factor step.

**Output.** `-o json` is what you want; the filter parses JSON exactly,
where `--text` can only guess by shape. `sbplus` already selects
JSON when stdout is not a TTY — which is always, for you — but pass it
explicitly so the intent is on the record.

## Recipes

Each of these assumes `SMARTBROKER_PORTFOLIO` is exported. Replace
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

**It fails closed.** Input it cannot read as JSON is refused rather than
guessed at — `<UNPARSEABLE n bytes>` and exit 65 — unless you passed
`--text`. JSON, one document or several back to back, terminal colour
codes and all, is judged field by field. Every field carries an explicit
verdict: masked, or listed as safe. Anything the filter has never heard
of comes back as `<REDACTED>` — so a field the API grows after this skill
was installed is hidden by default rather than printed by default.

Masked: account numbers of every spelling (`accountNumber`,
`custodyAccountNumber`, `customerNumber`, `counterPartyAccountNumber`,
…), `iban`, every name field including `accountName` and `portfolioName`,
`accountId` / `customerId` / `profileId` / `deviceId`, the OAuth token
fields, free-text booking fields (`bookingText`, `comment1`–`4`)
because that is where a counterparty's name lands on a bank statement,
an error body's `instance` (`<REQUEST_PATH>`) because the request
path embeds the identifiers it addressed, and its prose — `detail` and a
violation's `message` (`<FREE_TEXT>`) — because a validation message can
repeat the rejected value, a name or a short account number no shape
catches. `status`, `messageKey`, a `title` that is a standard HTTP reason
phrase (any other title is `<FREE_TEXT>`) and a violation's `attribute`
still tell you what went wrong.

Kept, because you need them to act and they identify nobody: order `id`
and `number`, `isin`, `exchange`, `units`, prices, fees, `status`, dates,
currencies, tradeability flags. Every kept string is still scrubbed by
shape, so a UUID, an IBAN or a run of eight or more digits quoted in
a kept string comes back as `<UUID>`, `<IBAN>` or `<ACCOUNT_NUMBER>`; a string
that is a whole decimal, such as a price, is left alone. Four are kept
verbatim, because you hand them back to a command or read them as dates:
an order's `number`, the `exanteRequestid` that `cost-report estimate`
takes, `tradeDate` and `valueDate` — each only while it has the vendor's
shape (digits; a UUID for the request id), and shape-scrubbed otherwise.

Two fields are decided by context rather than by name. A bare `id` is an
order's handle on an order but a portfolio's primary key on a portfolio,
so it is masked only when the object also carries `portfolioName`,
`portfolioType` or `tradingAllowed`. A `value` is a price on a quote but
free text on a key/value detail pair, so it is masked only when the
object also carries `key`. Pass `--mask-id` if you are looking at
something unfamiliar and want the stricter reading.

`partialExecutionSummaries` is a map keyed by order number, so its
all-digit keys survive and each summary is judged on its own; other keys
are shape-scrubbed, and two that scrub alike are numbered apart
(`<IBAN>`, `<IBAN> #2`). The
`properties` error bag is judged by member name against a schema of its
own: a string `messageKey` and a `violations` list survive, and inside
each violation an `attribute` that is a dotted path of known wire names
(anything else is `<REDACTED>`) and a `message`, masked as prose. A name
masked anywhere
is masked there too, and anything else — another member, a member at the
wrong level, or an allowed name holding something other than its type —
comes back `<REDACTED>`.
That is why a rejected order still tells you `messageKey` and which
attribute was wrong.

A key that is not a field name is scrubbed by shape, like a value. A
value with no key at all — a bare string at the top, or a top-level array
of them — comes back `<REDACTED>`: there is no field name to judge it by.

If a field you expected comes back `<REDACTED>`, that is the filter
working, not breaking. Say so and ask the operator rather than reaching
for `--no-` anything.

One weakness to respect: the plain-text path — `--text`, for `auth status`
and `auth list` output — matches by shape, not by
field name, so it is far weaker than the JSON path. It masks a
recognised shape whole and names the shape rather than guessing its
meaning: any UUID becomes `<UUID>`, an IBAN `<IBAN>`, and a run of eight
or more digits `<ACCOUNT_NUMBER>` — unless it is a ten-digit epoch
straight after an `iat`, `exp` or `expiry` label. Prefer `-o json`
whenever there is a choice. `--text` never weakens JSON: input that
parses is still judged by field name, and so is each JSON object found
inside text, printed on one line in its place.

Never quote a masked value in prose even if you somehow saw one, and
never write one into a file, commit message or issue.

See `reference.md` for the full command map, the exit-code table and what
to do when the session ends. Exit code 6 is retired in 1.0 and never
reassigned.

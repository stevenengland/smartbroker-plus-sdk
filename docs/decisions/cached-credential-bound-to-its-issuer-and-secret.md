# A Cached Credential Is Bound to Its Issuer and Its Secret

**PRD:** old#890  
**Status:** accepted

---

## Context

A cached credential is a token pair, the client secret it was issued with and
the authorization server that issued it. Until old#898 that server was stored
only in the credential's preferences row; it is now stored in the token row
beside the pair (see "The token row is the source of the issuer" below). Two failures
reached that material from a command the operator did not mean it for. They
are separate failures, each breaking a different operator expectation, so two
rules guard against them.

**old#886: a selector the command ignored.** The selectors `--env`,
`--auth-base-url`, `SMARTBROKER_ENV` and `SMARTBROKER_AUTH_BASE_URL` choose an
authorization server for `auth login`. `auth logout`, `auth refresh` and
`auth status` ignored them and acted on the active or named credential at its
own server. With a production credential active,
`sbplus --env sand auth logout` revoked the production session and deleted the
production credential, and `auth refresh` and `auth status` reported on
production while the operator believed they were looking at the sandbox.
Nothing was sent to the wrong server: the cached-client builder already sends
a credential's material only to its stored issuer (old#833). The harm was acting
against the operator's stated intent. The expectation broken: *a command runs
where I told it to, or not at all*.

**old#880: a supplied secret applied to a credential it did not belong to.** A
secret given with `--client-secret` or `SMARTBROKER_CLIENT_SECRET` was used by
every data command for whichever credential it ran as, and saved over that
credential's cached secret. After `sbplus auth use <alias>` with another
client's secret still exported, the next data command sent that secret to the
new credential's server and stored it there. The expectation broken: *a
credential keeps the secret it was given, and never receives another client's*.

Both rules existed as shared helpers after old#878, old#880 and old#886, but each
caller had to call them in the right order and pass the right values on. The
functions that send or save a credential's material took its target, token and
secret as separate arguments, so a caller could hand them material from three
different credentials and still type-check.

## Decision

### 1. A selector that names another server stops the command

A command acting on a cached credential refuses a selector that resolves to
another authorization server than the one stored for the credential: exit 2,
before any request and before any store change. Ignoring it would act where
the operator does not believe the command acts, which is old#886. Following it
would send the credential's refresh token and secret to a server that did not
issue them, which the old#833 rule forbids. Refusing is the only answer that
neither surprises the operator nor leaks material, and the message names the
way out: unset the selector, or switch credentials with
`sbplus auth use <alias>`.

`auth logout --all` checks every credential it would remove, including ones
with preferences but no token, before it revokes any, so one conflict removes
nothing. `auth status --all`, `auth use` and `auth list` send nothing and are
not checked: refusing them would block the operator from seeing or switching
away from the mismatch. `auth login` honours the selectors by design, since
choosing its server is what they are for.

### 2. Matching compares the resolved realm URL

The selectors and the server stored for the credential (in its token row
since old#898) are each resolved to the authorization server's realm URL, and
those are compared. `--env sand` and
`--auth-base-url` naming the sandbox realm are the same server and agree; a
spelling difference in how the server was selected never decides. With both
selectors given, `--auth-base-url` wins over `--env`, as it does for login.
The realm URL is the issuer: it is what the token and logout endpoints are
derived from, so it is exactly what would receive the credential's material.

### 3. Only two commands may bind a secret

`auth login` and `auth refresh --rotate-client-secret` may bind a supplied
secret to a credential. Every other command authenticates with the cached
secret, and a supplied one may only repeat it: one that differs, or one for a
credential with no cached secret, is refused rather than ignored, because
whoever exported it believes it is used. The refusal never shows a secret.

- `auth login --env` binds a supplied secret to the credential it names,
  before trying the cached one, because a rotated secret is one reason a
  refresh fails.
- A credential picked from the login list refreshes with its own cached
  secret only: an exported secret may belong to another client.
- `auth refresh --rotate-client-secret` saves the new secret only once the
  authorization server has accepted it.

### 4. A credential with no stored issuer recovers by logging in again

A credential whose token row records no authorization server has no server
its material may reach: a row an earlier release cached, or one whose named
environment no longer declares the server it stored. Its preferences can
name a server, but they cannot show that it issued the cached pair, so the
cached pair and secret are not used anywhere. Every command that would send
them stops before any request, and before it migrates anything, with a
message that names the credential and the exact login that binds one:
`sbplus auth login --env <env>`, `sbplus --auth-base-url <url> auth login`,
or, for a credential whose preferences name no server this version knows,
`sbplus --base-url <url> --client-id <id> auth login`. `auth status` shows
it as `LOGIN REQUIRED`; `auth list` lists it; `auth logout` removes it
locally without contacting a server and prints a note rather than a
failed-revocation warning. `auth login` replaces it with a browser login at
the server its preferences name (found by `--env` or in the picker, whose
note names that server before it asks for the secret), with a supplied or
prompted secret, never the cached one.

**What logout leaves open (old#916).** Removing such a credential locally sends
no request, so its server session may still be open, and a login joins the
open browser session rather than starting a new one. The logout note says
that no request was sent and the session may still be open, and names the
three steps that end it: the login above, run in the browser session the old
login opened so that it joins that session, then `sbplus auth logout`, which
now reaches the server, then a login again for a new session. A login in
another browser profile, or as another customer, joins a different session.
The login is the one the preferences give, and those may describe another
server than the one the old login used, as above; the note therefore says
the steps end the old session only at that server, which nothing cached
records, and that at another server it cannot be confirmed ended.
The note builds the login with the same helper as every other recovery
message, unchanged; after `auth logout --all` removed the credential's
preferences, that login asks for the client ID, and for a custom server the
API URL, which the note shows in the credential's name.

### The token row is the source of the issuer (old#898)

A login writes the pair, its secret, the authorization server that issued
it and the login's environment and alias in one replacement of the token
row, through the commit derived from its `LoginDestination`. That row is
the login's commit point: before it, the old row is usable at its old
server; after it, the new row at the new one, whatever fails next. The
preferences row and the active pointer follow as separate steps. A row
with binding data is written as schema v4; one without, as library
callers that set no issuer write it, is written exactly as the release
before this binding wrote a v3 row, so that release still reads it.

The issuer a cached credential's material may reach is read from that row
and from nowhere else: never from the preferences file, which a failed or
interrupted re-login can leave describing another login, and never from a
selector. `read_credential` resolves it once, from the same binding it
describes the credential by, and the target carries it; without a row, or
for a row that binds none, there is no issuer. The selector check compares
against it, and a row that binds no server is compared with the server its
preferences name instead, which is how `auth status` describes it; that
server is also where a browser login of such a credential goes.

The preferences file remains for what a token row cannot hold: a credential
that is configured but holds no token, because it was logged out or never
logged in, and a legacy row whose token row names no server, which its
preferences still describe until a fresh login binds it. Releases before
the binding read only that file, too. Where a bound row and its
preferences row disagree, the row wins, and a single logout, which keeps
the configuration, first rewrites the preferences row as the bound row
described the credential, so removing the row does not bring an older
description back. Both happen only while the row still reads as the
logout read it, the whole token compared, binding included, or a row that
did not parse still not parsing, checked under the token cache's lock
with the removal: a login another process completed after that read keeps
its row and its preferences, and the logout reports it as kept. The
active pointer is cleared only when it names a credential the logout
removed, so `logout --all` leaves a kept login active and says how many
it kept.

The same row describes its credential. `read_credential`, where the cache
view pairs an entry with the one read of its row, builds the entry from the
row's server, environment and alias wherever the row binds them, and from
the preferences row only otherwise; a bound row makes its credential a
configured one even without a preferences row. So alias resolution (which
searches credentials whose rows bind them first for an alias they carry,
while a reserved alias, which names a credential by its environment's API
URL, keeps the order of the preferences rows and then the token cache),
the login picker, `auth list`, `auth status` and login's alias prompt all
describe a credential as its row does, without a second read of any row.

### 5. The rules are values only their rule can produce

Each rule produces a value, and the code that sends or saves a cached
credential's material takes one of those values or builds one first.

- `CheckedTarget` (`_cli/_checked_target.py`) is a credential that passed the
  issuer rule, with the server its token row binds and the token snapshot it
  was checked with. `check_target` and `check_targets` take a `CredentialRead`
  (`_cli/_credential_read.py`), the entry paired with that snapshot, whole;
  only the command's `CacheView` builds one, so every command reads the row
  once, before the check, the entry and the row always belong together, and
  everything after the check uses that row. The issuer is the server that
  read resolved from the row's binding, and only `read_credential` reads a
  row's binding. The entry is the one the read built, so
  the target holds one description of its credential: the row's, where the
  row binds it. `binds_issuer` says whether a cached row binds a server, and
  `require_login_server` names where a browser login of the credential goes:
  that server, or for a row that binds none, the one its preferences name.
- `SecretPolicy` (`_cli/_secret_policy.py`) names how a command chooses its
  secret, as one of `REUSE_BOUND`, `ROTATE`, `LOGIN_TARGETED`,
  `LOGIN_PICKED` or `LOGIN_NEW`. Its one function, `choose_secret`, is the only code that reads
  a supplied or cached secret, and it reads the cached one only from the row
  its checked target carries. It returns the secret together with whether
  the command binds it: a secret the operator supplied, or will type at
  login's prompt, binds; one reused from the cached row does not.
- `TokenSnapshot` (`_cli/_token_snapshot.py`) is the one read of a credential's
  token row, kept with its cache key. A command decides whether to proceed,
  what to send and which error to report from that one read, even if another
  process changes the row meanwhile. `auth status` and `auth logout` read it
  before their check as the other commands do; reading raises nothing, so
  which error a command reports first is unchanged. The row is one value in
  one of three states: a token, a row that is there but does not parse, or
  no row, as the public `FileTokenCache.read_row` tells them apart from one
  read of the cache file. An unparsable row reads as no token, so nothing is
  prepared from it, and logout can still remove it.
- `PreparedCredential` (`_cli/_prepared_credential.py`) binds a checked target,
  the token its snapshot read and the secret its policy chose. It takes the
  row only through the target. Only
  `prepare_credential` builds one, and it applies the policy before any
  request, so `logout --all` refuses a secret before its first revocation.
  `make_client` builds one from the context, and the `ClientSession` it
  starts carries it as its only credential material: session persistence and
  automatic re-login read the row, client id, issuer and secret from it.
  `make_cached_client`, `refresh_bearer` and logout's revocation take one.
  The status block view takes a `CheckedTarget` and prints its snapshot.
- `LoginDestination` (`_cli/_login_destination.py`) is where login's browser
  exchange goes: a new credential at the server the selectors name, or an
  existing credential at its own server, with the supplied, cached or
  prompted secret, and the environment and alias the login saves with the
  pair. The cached secret is reused only from a row that binds its server.
  `named_destination` adds the alias a new credential's login asks for
  after its secret. `make_login_client` and login's code exchange take one.
- `TokenCommit` (`_cli/_token_commit.py`) is how a command writes the token
  it obtained: create the row, replace whatever row is there but never a
  removed one, or replace only the row it started from (old#881). A refresh
  renews its row, so even a rotation, which binds a secret, writes only
  while the row still binds the server, environment and alias it started
  from, judged under the cache lock with the write. It is derived
  from the value the command sends, never assembled beside it:
  `refresh_commit` takes only a `PreparedCredential` and `login_commit` only
  a `LoginDestination`. The row it starts from, and writes under, is the one
  that value's token and secret were read from, and whether it binds a
  secret is what the value's policy chose. `refresh_bearer` and login's code
  exchange derive it themselves, so no caller passes one.

What the type checker enforces:

- Every sink above takes the bound value, never a target, a token and a
  secret as separate arguments, or a secret as a bare `str`.
- A token commit's producers take only the prepared value or the login
  destination, and the functions that write a token take no commit, so a
  commit cannot start from another row than the one its credential was read
  from, or bind a secret its policy reused.
- The issuer check cannot run without the row: `check_target` takes the
  sealed `CredentialRead`, the entry and the one read of its own row, and
  `prepare_credential`, `fallback_destination` and `choose_secret` take no
  row of their own, neither a snapshot nor a cached token, only the one the
  target carries.
- A policy that does not fit the call site is a type error.
  `prepare_credential` takes only the four policies for a credential the cache
  holds, `fallback_destination` only `LOGIN_TARGETED` and `LOGIN_PICKED`, and
  `choose_secret` pairs `LOGIN_NEW` with no target and every other policy with
  a checked one.

What is checked only at run time:

- That a read pairs an entry with its own row. `read_credential` reads the
  row under the entry's key and is the only producer of a `CredentialRead`,
  so `check_target` has no second pairing to compare, and the preparation
  steps compare no keys themselves.
- A policy that reaches a function past the type checker, for example through
  `Any`. It raises `ValueError` before any secret is read. Each of the three
  refusals covers a case the others do not reach: `choose_secret` refuses a
  policy that does not fit its target; `prepare_credential` refuses
  `LOGIN_NEW` for an empty row too, which never reaches `choose_secret`; and
  `fallback_destination` refuses `REUSE_BOUND` and `ROTATE`, which
  `choose_secret` accepts, before its issuer check.
- Construction. Each value raises on any construction its producer did not
  make, including `dataclasses.replace`, `copy.replace` and
  `type(value)(...)`: its producers pass their module's private `Seal`
  (`_cli/_seal.py`) as the proof, and no other object passes.

What a syntax walk checks:
`tests/architecture/test_cli_credential_seam_invariants.py` asserts the
following.

- No module but its own builds one of these values.
- Only the client factory builds a `ClientSession` or an SDK client.
- Only the CLI app builds a `CliContext`.
- No `client_secret` attribute is read outside the secret policy.
- No CLI module reads the SDK client's private secret.
- No `dataclasses.replace` or `copy.replace` call sets `client_secret`, or
  sets fields through a `**` keyword the walk cannot name.

The same test reads the signatures: the token commit's producers take only
a `PreparedCredential` or a `LoginDestination`, the issuer check takes the
read, and the consumers of a checked target, `choose_secret` among them,
take no snapshot or cached token of their own.

A read is seen in every form that names the attribute literally:

- a dotted read;
- a string, as `getattr`, `operator.attrgetter` or a `**{...}` keyword take
  it;
- a keyword in a class pattern.

## Rejected alternatives

- **One shared resolver plus a test that each command calls it.** A syntax
  test can see that a call happens, not that the values reaching a sink came
  from it, or from the same credential. Its per-command messages and error
  orders would also make its interface about as large as its implementation.
- **A chosen-secret value passed next to the target and the token.** Three
  loose arguments type-check even when they belong to three credentials; one
  value built by one function binds them.
- **Choosing the secret inside the client builder.** Logout's refusal would
  move into the revoke loop, after earlier revocations, where failures become
  warnings.

## Consequences

- A command acts on its token row as it was when it read it. If another
  process refreshes or rotates the credential while the command runs, the
  command still sends the pair and secret it read, and the server may reject
  that pair as already used. Re-reading would let a row the command never
  checked decide what it sends. When it writes its token, the commit rule
  decides under the cache lock whether the row it read may still be
  replaced: a row another command changed or removed meanwhile is left
  alone, and the command reports that instead of success. Session
  persistence follows the same rule for the row it last saw.
- The commit and the secret choice can no longer drift apart. The price is
  that `choose_secret` answers two questions, which secret and whether it
  binds, and a new credential's login reads its row inside
  `new_credential_destination`, after the secret prompt, which is where
  login has always read it.
- Login applies its policy twice for an existing credential: once to prepare
  the refresh, and again for the browser fallback after a failed refresh.
  Both uses read the same snapshot, and the `LOGIN_*` policies never refuse,
  so the second use cannot change the outcome, nor the commit derived from
  it: both bind exactly when the secret is supplied or typed.
- A command can still name a policy that type-checks but is wrong for it, for
  example `LOGIN_TARGETED` in a data command. Nothing but review and the
  command's own secret-rule tests stops that; the types only stop a policy
  that makes no sense at the call site.
- Some ways of reaching a secret are beyond a syntax walk:
  - an attribute name computed at run time;
  - a class reached through `type(value)` and called;
  - a value forged with `object.__setattr__` or `__new__`.

  These are deliberate subversion, not a slip a review would miss. The
  construction refusal still stops a class reached through `type(value)`.
- The one-read contract is pinned through the CLI. The tests change a row
  right after the command's first read, and check that the data command,
  `auth refresh`, login (its fresh-token shortcut, refresh and browser
  fallback), `auth logout` (single and `--all`) and `auth status` (active,
  named and `--all`) still send, prompt for or report what that read found. Where the
  row was removed meanwhile, a refresh or login still sends what it read,
  then reports that the credential was logged out meanwhile rather than
  recreating the row.
- Every command that checks a target now reads its row first, `auth status`
  and `auth logout` included, so a row is read even where the check then
  refuses the command. The read changes nothing on disk, and the order of
  the reported errors is the one the refusal-precedence tests pin.
- A command retried after an automatic re-login runs as its re-authenticated
  `ClientSession` (old#896): inside `resume_session`, `make_client` returns that
  session's client without resolving the active credential, opening the
  credential cache or reading the row again, so neither a switched active credential nor a pair a concurrent
  login wrote under the same key reaches the retry, and session persistence
  still leaves that row alone. A row a logout removed while the browser was
  open stops the command before its retry with the "logged out meanwhile"
  error and exit 2, as for `auth login` and `auth refresh`: the re-login
  acts on the outcome of the one write that stored its pair. Its exchange
  runs on a client with no rotation hook, and `log_in_again` seeds the
  session's client and writes the pair once, through the token cache the
  command itself opened (the session's), so no second write can find
  a row a login recreated after the first found it gone; an unwritable
  cache fails the command.
  The retry prints the near-end notice only when the re-login reported
  another end than the first attempt announced. A command with no session
  of its own, `auth refresh`, re-raises the ended session instead of running
  again. `tests/architecture/test_cli_resumed_session_invariants.py` checks
  that `make_client` opens with handing the resumed client back, that the
  path doing so calls only an allow-listed few steps, and that the
  resumption ends however the retry exits;
  `tests/architecture/test_cli_relogin_write_invariants.py` checks the one
  write.
- Automatic re-login and `auth login` share the browser step,
  `exchange_in_browser` (`_cli/_browser_exchange.py`), but not the
  destination or the commit. A re-login neither creates a row nor binds a
  secret: it keeps the command's `PreparedCredential`, never prompts for a
  secret, exchanges on a fresh client built from it and leaves the write
  to session persistence. `tests/architecture/test_cli_browser_exchange_invariants.py`
  checks that no other CLI module takes one of the browser steps.
- The token row is the source of the issuer (old#898). Every CLI login cached
  by an earlier release has no issuer in its row, so each one needs one
  fresh `auth login` after upgrading, even one whose token is still valid.
  Rows the CLI rewrites keep their binding without any writer naming it:
  a refresh derives its row with `CachedToken.renewed` from the row it
  started from, session persistence (an automatic re-login's write
  included) with `dataclasses.replace` of the row the session was prepared
  from, and only the browser login builds a row from a token response,
  with its destination's server, environment and alias.
  `tests/architecture/test_cli_issuer_binding_invariants.py` checks that
  no other CLI module resolves a stored credential's server or builds a
  token row. A row without an issuer never reaches a `ClientSession`, so
  automatic re-login never sees one.
- A login acts on its one read of the row, like every command. Another
  login that binds the row elsewhere after that read is not seen: what the
  login sends is the material it read, to the server that row binds, and
  its write follows the commit rules. A refresh, or a browser login that
  reused the cached secret, keeps a newer row it lost its write to. It
  then activates the credential only while that row still binds the server
  the login was sent to, verified by the binding rule every read applies
  and judged with the activation under the token cache's lock; a row bound
  to another server, to none, or unreadable is left inactive, and the login
  exits 1 naming the command that logs in to it again, while a row a logout
  removed meanwhile fails the login as logged out meanwhile. A browser login that binds a
  supplied or typed secret replaces whatever row is there, as every
  binding commit of a login does. A valid-token activation sends and writes
  nothing, so it activates the credential the login read without looking
  at the row again. A secret rotation that finds its row bound elsewhere
  by then writes nothing and fails, saying that the new secret was not
  saved, even though the server it read has already accepted that secret.
- The one-credential-per-environment rule exists once:
  `CacheView.environment_holder` judges each credential's environment as
  its read describes it (the row's where the row binds it) and still
  counts a preferences row that does not parse. The preferences store no
  longer checks it on save. A new credential's login judges it on its own
  view before the browser opens. Every browser login whose row would claim
  a named environment, a configured credential's included, judges it again
  in `run_pkce` (`_cli/_environment_claim.py`) on a fresh view of the cache
  right before its token row is written, so a credential that claims the
  environment while the browser is open is refused before this login
  commits, including one the login replaced and that was logged in to
  again meanwhile. That fresh view is read only for what other credentials
  claim: only the key the login writes under is left out unread, so the
  login still acts on its one read of its own row. Nothing is locked between the second check and
  the token write, so two logins of different credentials for one
  environment that both pass it in that instant can both succeed, leaving
  two credentials claiming that environment. Holding the cache lock across
  both is left open, as is refusing URL userinfo in `--base-url` at input.
- A preferences write or an activation that fails after a login's row is
  written is reported as itself, saying the login was saved; activation
  is attempted after a failed preferences write, and a failed activation
  names a command that activates that credential. The command exits 1.
- Every command reaches the cached credentials through one
  `CredentialCache` (`_cli/_credential_cache.py`): `auth logout`, `auth
  refresh` and `auth status`, single and `--all`, `auth list`, `auth use`,
  `auth login`, and the data commands through `make_client`. Reading the
  cache changes nothing. It returns a `CacheView` in which the aliases a
  legacy preferences row will get are already derived, by the same rules
  the migration writes. A credential leaves the view only as a
  `CredentialRead`, its entry with the one read of its token row, and every
  query a command makes goes through the one method that pairs them; no
  caller reads the preferences rows. Renaming the legacy files, writing
  those aliases back and announcing the ones written is one step that takes
  the view and returns the stores the command writes through; nothing else
  hands them out. A command that checks a selector reaches that step only
  through `CredentialCache.migrate`, which also takes what its selector and
  secret checks produced, so it cannot persist anything before them; `auth
  refresh` and the data commands raise the missing-issuer refusal before it
  as well. The commands that check no selector migrate through
  `migrate_unchecked` ahead of their first write: right after reading, or
  for `auth use` right after its no-credential check, before it looks the
  alias up, an order kept as it was rather than one the interface requires.
  Login reads and migrates once. Every refusal of a command that checks a
  selector (a conflicting selector, judged against the server the row binds,
  a secret that is not the bound one, a missing server, a row that binds no
  server, a missing token, an unknown alias, a raw cache key, no active
  credential) therefore leaves a cache an older `sbplus` wrote
  exactly as it was, legacy file names included, and prints neither a cache
  key nor URL userinfo, for the auth commands and the data commands alike.
  The announcement of a migrated alias names the key without its URL
  userinfo.
- Because every query reads through `CacheView.read`, the rule that lets a
  bound row decide its credential's alias and environment lives in what
  that method pairs, and alias resolution, the login picker, `auth list`
  and login's one-per-environment check see it without a second read. The
  sandbox credential tool and the file-backed sandbox token source, which
  build no `CacheView`, compare the configuration with the binding of the
  token row they load, through the public `CachedToken`.
- The stores in `_auth` hold no migration policy and import nothing from
  `_cli`. One rule, `LegacyFilename`, says which file a store reads while
  only the file an older `sbplus` wrote exists, and both stores use it.
  Clearing the active pointer removes a legacy pointer as well, so it cannot
  come back from that file. The SDK's public `ActiveCredentialStore` holds
  one active-pointer file, keeps renaming the legacy file when it is built
  and exposes no migration step; the CLI never uses it.
- Those commands resolve their targets once, from the cache as they find it
  when they start reading it. A change another process makes before that,
  such as `auth use` or a login adding a row, is resolved and checked like
  any other; one made after they read their targets' rows changes neither
  what they checked nor what they act on. `logout --all` removes the
  preferences rows of the credentials it checked, not rows added meanwhile.
- `auth logout`, single and `--all`, removes a selected token row it cannot
  parse, revoking only rows that parsed. It prints one stderr line per such
  row, naming the credential without URL userinfo and saying that its server
  session could not be ended, and exits 0. A supplied client secret is not
  compared for such a row, since no secret is chosen for it. The token
  cache tells such a row from a missing one: `FileTokenCache.read_row`
  classifies the row from one read of the cache file, so a row another
  process removes as logout reads it is a missing row, not an unreadable
  one. `load` goes through it, and the one-read tests arm their change on
  it, so a second read of a row through either still turns them red.

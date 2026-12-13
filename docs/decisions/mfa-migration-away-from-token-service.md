# MFA Migration Away from the Token Service

**PRD:** old#644, old#833
**Status:** accepted — complete (phase 3 lands in 1.0.0)

---

## Context

Smartbroker+ guards order placement, modification and cancellation behind a
second factor. Today that factor is a separate token minted by the vendor's
token-service and sent as its own header alongside the OAuth bearer. The whole
lifecycle — minting, polling for approval, caching, refreshing, the 401 cascade
that re-mints, the `sbplus auth 2fa` command group and the `--2fa-token` flag —
exists to serve that one header. It is documented in
[`2fa-cli-and-token-lifecycle.md`](2fa-cli-and-token-lifecycle.md).

The vendor intends to move the second factor into the login flow. Once that
happens the bearer already carries the factor, the token-service call becomes
pointless, and the extra header becomes at best ignored and at worst rejected.

The vendor has given **no decommissioning date**. That is the whole difficulty:
the change is certain in direction and unscheduled in time, and it arrives from
outside this repository. A migration written as one large pull request would be
started on the day of the request and land weeks later, with the SDK broken in
between for anyone whose account the vendor has already flipped.

Detection is a second difficulty. The vendor is under no obligation to announce
the flip on a channel we watch, and the first observable symptom may be a user's
order failing. Anything we build to detect it automatically — a canary, a
scheduled probe — is itself a piece of infrastructure to maintain against an
API we do not control, for an event that fires once.

## Decision

**Split the migration into a cheap phase now and a one-token flip later, and
carry the vendor unknowns in a written register rather than in code.**

**Phase 1 (this PRD).** Introduce a single internal migration default that can
suppress the entire 2FA step, defaulting to today's behaviour. Prepare every
disabled-mode branch — transport omission, CLI resolver omission, Python
deprecation warnings, CLI warning and no-op behaviour, suppression of the
interactive reacquisition retry — and exercise them explicitly in tests while
they stay dormant. Decouple the incidental tests that name 2FA only
incidentally. Harden sandbox redaction against the vendor deleting the
token-service specification from the documentation mirror. At the end of phase
1 the public surface, the wire behaviour and the cache format are byte-for-byte
what they are today.

**Phase 2 (triggered by the vendor).** Record durable evidence of the vendor's
request in this record, then change the one shared default. The prepared
warnings and no-ops become active through that same change. Delete nothing.

**Phase 3 (1.0).** A follow-up removal PRD deletes the 2FA modules, exports,
CLI commands, flag and cache field against the code and vendor reality that
exist when 1.0 is scheduled.

**Detection stays manual.** No canary, no reachability probe, no automated
watch is built. The contingency register below is the early-warning capability
in full: it exists so that a surprise is diagnosed in minutes from a written
signal rather than reverse-engineered from a user's bug report.

### Contingency register — vendor unknowns

What cannot be prepared, what to watch for, and where a fix would land. This
table is the living part of this record and is updated as signals fire.

| # | Unknown | Signal that it fired | Blast radius | Where the fix lands |
|---|---|---|---|---|
| 1 | Whether the vendor **rejects** a stray 2FA header or ignores it | A 4xx on order placement from an un-upgraded install while a current install succeeds | Every version pinned before the flip breaks simultaneously; we cannot force an upgrade | Emergency patch release of the phase-2 flip plus a consumer advisory. Nothing is preparable. |
| 2 | Whether "MFA in login" is a **transparent token claim** or a **step-up challenge** | 401/403 at guarded endpoints carrying a step-up hint — a `WWW-Authenticate` challenge, an `acr` requirement, or an `insufficient_user_authentication` error | Reopens this migration: a challenge means new re-authentication code, not a deletion | OAuth authorize-URL construction plus a new challenge handler. The vendor states it will be transparent; this is the single largest downside risk. |
| 3 | Whether MFA-bearing sessions get **shorter refresh-token lifetimes** or require full re-authentication | Refresh failures noticeably sooner than today; the sandbox CI token pair expiring faster than the documented cadence | Long-running automated flows and the environment-variable CI token path | Token-cache safety margins and the development guide's token-resolution section. |
| 4 | Whether the authorize URL gains **required parameters** such as `acr_values` or `prompt` | `invalid_request` from the authorization endpoint on a previously working login | One-line change in both OAuth flavours | Authorize-URL construction. Cheap to fix, impossible to guess in advance. |
| 5 | What the token-service **returns while being decommissioned** — 404, 410, 503, or a hang | Sandbox reachability tier reporting a new failure shape from the token-service | Determines whether un-upgraded installs fail fast or hang, which sets the urgency of the advisory in row 1 | Nothing preparable; it informs advisory wording and support answers. |
| 6 | Whether the vendor flips **production before sandbox** | Production behaviour diverging from sandbox on guarded endpoints | We would have to ship the flip on the vendor's word with no sandbox proof | Accepted risk. The flip is small enough by then to review by inspection. |
| 7 | The **new error shape** at guarded endpoints once MFA is server-side | Vendor error codes arriving that the mapping layer does not recognise | The error-mapping invariants and the exception hierarchy | Exception mapping. The current mapping is pinned by an architecture test, which will surface the drift. |
| 8 | Whether the documentation mirror **drops** the token-service specification and the 2FA request collection | A mirror hydration that no longer contains those paths | Sandbox capture redaction | **Preparable, and prepared in phase 1** — the only row of this table with a deliverable. |
| 9 | Whether the token-service **stays alive but stops being honoured** | 2FA tokens still mint successfully while guarded calls also succeed without one | None directly, but this is the earliest positive confirmation that the flip has happened | Informs the manual watch. Worth checking deliberately when the vendor makes contact. |

One question is closed rather than open: the vendor's guide writes the header
in mixed case while this SDK sends it upper-cased. HTTP header field names are
case-insensitive, the redaction layer matches case-insensitively, and no code
depends on the casing. No action.

### Owning and reviewing the register

The **repository maintainer** owns the register. Because detection is manual,
ownership is what keeps the table from going stale, and the review points are
deliberately tied to moments that already happen rather than to a calendar:

- **On every documentation-mirror hydration.** Row 8 is checked directly —
  whether the token-service specification and the 2FA request collection are
  still present — and the rest are re-read against whatever vendor
  documentation changed.
- **Whenever the sandbox observes a token-service failure.** Rows 5 and 9 are
  the ones a new failure shape speaks to, and the observed shape is recorded
  in the row it fired.
- **Before the shared default is flipped.** The pre-flip review is the one that
  gates phase 2; see below.

This arrangement is reconsidered by the follow-up 1.0 removal PRD, at which
point the register's subject is being deleted.

### Recording the vendor trigger

Before the shared default is flipped, this record is updated with:

- the **date** of the vendor's switch-off request;
- a **durable source or reference** for it — a written statement, a
  documentation revision, a support ticket — durable meaning it can still be
  read by someone auditing the flip a year later;
- **which contingency rows have fired**, with what was observed.

Written vendor direction is sufficient. Sandbox confirmation is desirable but
not required, because production-before-sandbox (row 6) is an accepted
contingency rather than a blocker.

#### Trigger evidence (phase 2)

- **Request.** Smartbroker+ announced the production cutover from the 2FA
  procedure to MFA-in-login by mail: production switches in the night from
  2026-11-30 to 2026-12-01, the API is only partly available from
  2026-11-30 23:00 to 2026-12-01 06:00 (no time zone given; presumably
  German local time), the 2FA procedure is switched off with the cutover
  and there is no parallel operation. The mail's received date was not
  recorded. The vendor has since confirmed the production side in writing:
  a stray or invalid `X-2FA-TOKEN` header is accepted and ignored, guarded
  endpoints show no step-up challenge and no new error shape, the
  token-service is decommissioned about a week after the cutover and the
  transaction-service about two weeks after it.
- **Durable reference.** The written statements are recorded in PRD old#833
  (opened 2026-11-25), whose problem statement is the trigger record. The
  mail is paraphrased in spike #14 and kept in the private vendor mirror;
  vendor material is not copied into this repository.
- **Sandbox.** The sandbox was migrated first, so the flip was proved
  against it before production: spike #14 ran the full mutating tier with
  the switch off (`33 passed, 3 skipped, 2 xfailed`, place, modify and
  cancel across every order model) without the header, a step-up or a new
  error shape.

#### Contingency register — observed state before the flip

Sandbox observations from spike #14 (round three, 2026-11-25) and the
vendor's written statements recorded in old#833. Shapes only; no identifier
or token was recorded.

| # | Fired | Observed |
|---|---|---|
| 1 | No | A stray header is **ignored**, not rejected: a random UUID as `X-2FA-TOKEN` was accepted on place, modify and cancel on the sandbox; the vendor states the same for production. |
| 2 | No | **Transparent.** No step-up challenge across the whole mutating tier with the header omitted. |
| 3 | **Yes** | Access tokens live 180 s. The refresh token is **absolute**: it ends 30 days after the browser session's `auth_time`, refreshing does not move it, and a re-login inside the same browser session keeps the old end. The SDK does not record the end (`TokenResponse` drops `refresh_expires_in`). Fix lands in PRD old#833 (session lifetime), not in this flip. |
| 4 | No | No new authorize parameter; the unchanged authorize URL logs in. The login gains an app approval (after a one-off SMS binding). |
| 5 | Observed | On the sandbox the token-service still mints (`PENDING`), sends no push, and the token flips to `INVALIDATED`; an earlier `500` was a vendor deployment. On production the vendor decommissions it about a week after the cutover. Consequence for un-upgraded installs: 0.16.x refuses or waits on guarded commands for an approval that never comes, so it cannot trade after the cutover although the server would accept the order. |
| 6 | No | **Sandbox first** — the sandbox was already migrated before production. |
| 7 | No | No new error shape at guarded endpoints; the same RFC 9457 problems as before. |
| 8 | No | The mirror still carries the token-service specification and the 2FA bruno folder; the specification files could not be re-fetched from the vendor portal. |
| 9 | **Yes** | The token-service answers but is no longer honoured: its tokens never become approvable and the header they would feed is ignored. |

Not observable on the sandbox and left to the vendor: what a 2FA-era
session does on production after the switch, and whether production
enforces the header before the window opens.

#### Vendor statements, dated

Written statements from Smartbroker+, as recorded in spike #14 and PRD old#833.
Vendor material itself is not copied into this repository.

- **Before 2026-11-23** (announcement mail, received date not recorded):
  production cuts over in the night from 2026-11-30 to 2026-12-01; the API
  is only partly available from 2026-11-30 23:00 to 2026-12-01 06:00; the 2FA
  procedure is switched off with the cutover, with no parallel operation.
- **2026-11-25:** after the cutover the API accepts and ignores
  `X-2FA-TOKEN`; the token-service stays alive about one more week (around
  2026-12-02, exact date unconfirmed); the transaction-service is
  decommissioned about two weeks out (around 2026-12-09, exact date
  unconfirmed).

Questions still open with the vendor on 2026-11-25, ahead of 1.0.0 and of
the production cutover: whether production
keeps delivering 2FA pushes during the token-service's last week, whether it
enforces the header until the window, whether sessions opened before the
cutover survive it, and whether the 30-day limit is the same SSO-session
maximum on production.

#### Phase 3 outcome (1.0)

PRD old#833 removed the subject of this record rather than adapting it:

- The release switch, every dormant branch, the 2FA clients, token sources,
  exceptions, guard transport, cache record, `sbplus auth 2fa` and the
  `--2fa-token` options are deleted. CLI exit code 6 is retired and never
  reassigned.
- The transaction-service client and its CLI group are deleted too. The
  old#652 amendment that would have deprecated them first never landed, so
  their removal arrives unannounced; the
  [upgrade guide](../upgrading_to_1_0.md) says so.
- No 0.17 is released on its own: the flip (old#652) and the removal ship
  together in 1.0.0, directly after 0.16.0.
- This supersedes old#644's decisions that the 2FA exception and exit code 6
  survive through 1.0 (rows 2 and 7 never fired, so the server has no MFA
  rejection left to classify) and that the cache schema is bumped at 1.0
  (the cache stays on v3; an older reader can parse every 1.0 file).
- Row 3 — the one row with lasting consequences — became the session-lifetime
  work recorded in
  [`absolute-session-lifetime-from-the-token-endpoint.md`](absolute-session-lifetime-from-the-token-endpoint.md).
- Row 8 is moot: the sandbox redaction no longer reads either retired
  specification.

The register is closed. Detection stayed manual throughout, as decided, and
every row that mattered was answered by the sandbox ahead of the production
cutover.

## Status

Complete. Phase 1 shipped the migration default, the dormant branches and the
redaction hardening under PRD old#644. Phase 2 (old#652) recorded the vendor trigger
above and turned the shared default off. Phase 3, PRD old#833, deleted the
second-factor and transaction-service surface for 1.0.0, which is to be
released ahead of the 2026-11-30 cutover.

[`2fa-cli-and-token-lifecycle.md`](2fa-cli-and-token-lifecycle.md) is
superseded by this record as of 1.0.

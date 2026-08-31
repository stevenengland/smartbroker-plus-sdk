# MFA Migration Away from the Token Service

**PRD:** #644
**Status:** accepted — phase 1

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

*Vendor request: not yet received. No contingency rows have fired.*

## Status

Accepted; phase 1 in progress. The migration default, the dormant branches and
the redaction hardening ship under PRD #644. Phase 2 is unscheduled and waits
on the vendor.

[`2fa-cli-and-token-lifecycle.md`](2fa-cli-and-token-lifecycle.md) remains in
force: its locked choices describe the behaviour phase 1 preserves unchanged.
It carries a pointer to this record and moves to superseded at 1.0, not before.

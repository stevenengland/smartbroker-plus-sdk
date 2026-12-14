# Exposed Wire Status and Final Attempt over Cause Chains

**PRD:** old#802  
**Status:** accepted

---

## Context

A consumer of the SDK could not tell, through the public surface, how a
failed call ended.

When a safe request ran out of retries the SDK raised `RetryExhaustedError`,
which carried a message and nothing else. The error from the final attempt
was attached only as `__cause__` — a Python mechanism, not a documented
contract. A consumer that needed to know whether the last attempt met a
server fault or never got an answer had to walk the cause chain.

When the vendor answered with a `5xx` the SDK raised `ServerError`. Which
`5xx` it was could be read only when the body happened to be an RFC 9457
problem document, and then only as the status the body claimed. A gateway
page, an empty body or any other payload left the status in the message text
alone.

A downstream trading system has to treat a server fault differently from a
transport failure, and wants to record which status arrived so that the next
sighting can tell a `503` from a `500`. It will not read cause chains or
parse messages, so it was blocked on the SDK (intake old#801).

## Decision

Two public, typed, documented facts are added to the error surface, and each
can be read in exactly one way.

### 1. `status_code` lives on the base exception

`SmartbrokerApiError.status_code` is an `Optional[int]`, set through a
keyword-only constructor argument that defaults to `None` and stored as a
plain attribute. It is on the base rather than on `ServerError` because the
response-to-exception mapping picks its class dynamically and constructs
every candidate the same way; an attribute on one class would need a
class-specific branch in the mapping. `message_key` sits on the base for the
same reason (see
[`exposed-message-key-over-exhaustive-refusal-classes.md`](exposed-message-key-over-exhaustive-refusal-classes.md)).
`ServerError.status_code` is satisfied by inheritance.

### 2. It is the wire status

The value is the status of the HTTP response. A problem document's own
`status` stays readable on `problem_detail` and never fills `status_code`.
When the two disagree — an intermediary answering for the vendor, or relaying
a body under a status of its own — both remain readable and neither is
corrected.

### 3. Two places fill it, and nothing assigns it afterwards

The centralized response mapping passes the response status to every
exception it builds, keyed or status-derived, with a problem body or without.
The OAuth error mapping does the same for the token and logout endpoints.
When this record was written, classification there was otherwise unchanged
and a token-endpoint `5xx` was an `AuthenticationError`; that question was
later answered by
[the retry-scope record](retry-replays-only-the-request.md): a token-endpoint
`5xx` is now a `ServerError`, and it is still not retried.

Exceptions that no response produced carry `None`: `NetworkError`,
`RetryExhaustedError` itself, and the two-factor errors, which the SDK raises
from its own reading of the approval flow. `ResponseParseError` keeps its
stricter contract — it requires a status and narrows the attribute to a plain
`int`.

### 4. `last_error` is required and typed as the base exception

`RetryExhaustedError.last_error` is a required keyword-only constructor
argument and is never `None`. An optional attribute would oblige every
consumer to write a fallback branch for a case the SDK can rule out. It is
typed `SmartbrokerApiError` rather than as the union of today's two retryable
classes: the narrower type would freeze the retryable set into the public
signature, so that retrying a third class later would be a type-level break.

The exhaustion error is still raised from the final attempt's error, so
`last_error` and `__cause__` are the same object, and the message is
unchanged.

### 5. Nothing is delegated

`RetryExhaustedError.status_code` stays `None` and its `message_key` and
`problem_detail` stay empty. The status of an exhausted retry is read from
`last_error`. Its constructor accepts neither a status nor a problem detail,
so this holds by construction.

### 6. The final error exists by construction

Every retried request makes a final attempt whatever the retry count, and the
error that ends it is the one `last_error` carries. The type checkers see a
non-optional `last_error` without an assertion or a suppression.

The retry policy rejects a negative retry count at construction. Such a count
means nothing, and it would misreport the exhaustion.

> **Amended by** [Tests Reach the SDK Through Its Public Surface](tests-through-the-public-surface.md)
> (2026-11-28, old#702): the retry count is no longer configurable, so there is
> no policy to construct and no negative count to reject. The transport
> retries a fixed three times, and a final attempt still always runs.

### 7. The CLI reads the same facts

When retries are exhausted the CLI prints `last error: <Label>: <message>`
beneath its headline, and under `-v` its `status:` line shows `status_code` —
the final error's, for an exhausted retry — falling back to the problem
document's status. Exit codes and labels are unchanged: an exhausted retry
exits with its own code whatever the final error was.

> **Amended by** [Tests Reach the SDK Through Its Public Surface](tests-through-the-public-surface.md)
> (2026-11-28, old#702): the fallback to the problem document's status is
> removed. The `status:` line shows the wire `status_code` only, and is
> omitted when no response arrived.

## Rejected alternatives

- **`status_code` on `ServerError` only.** What the intake literally asked
  for. It needs a class-specific branch in a mapping that otherwise builds
  every class identically, and it leaves a keyed refusal on a `5xx` — which
  maps to its key's class, not to `ServerError` — without a status.
- **Filling `status_code` from the problem document.** It would be absent for
  every body that is not a problem document, which is the case that prompted
  the request, and wrong whenever an intermediary rewrote the status.
- **An optional `last_error`.** Kinder to hand-built instances, at the cost
  of an "unknown ending" branch in every consumer.
- **Typing `last_error` as `ServerError | NetworkError`.** More precise
  today, a breaking change the day a third class is retried.
- **Delegating `status_code` from the exhaustion error to its final error.**
  Convenient, but it makes two ways to read one fact and blurs "this
  exception was built from a response" with "an earlier one was".
- **An attempt history or an attempt count.** No consumer asked for it, and
  the final attempt is the one that decides how the request ended.

## Consequences

- Constructing `RetryExhaustedError` without `last_error` is a `TypeError`.
  This is a deliberate break for hand-built instances, accepted while the SDK
  is pre-1.0. Inside the package it is built in one place, shared by the sync
  and the async transport.
- A consumer classifies an exhausted retry with `isinstance` on `last_error`
  and reads `last_error.status_code`; no cause chain, no message parsing.
- "Status" now has two meanings on an exception. The glossary names them
  *wire status* and the document's status and flags the ambiguity.
- `ServerError` is still not the set of all `5xx` responses: a keyed refusal
  on a `5xx` keeps its key's class. Carrying the status changes neither
  classification nor retry eligibility; a consumer that means "any `5xx`"
  reads `status_code`. Whether a token-endpoint `5xx` should become a
  `ServerError` was answered later by
  [the retry-scope record](retry-replays-only-the-request.md): it is one now,
  and it is still not retried.
- A request for a status-specific exception class, or for a per-class status
  attribute, is answered by this record: the status is a value on the base.

# Fail-Closed Error Excerpt over Body Masking

**PRD:** #27  
**Status:** accepted

---

## Context

An error response of the API is not always a problem document. A layer in
front of the order engine may answer with a framework's default error body, a
gateway page or nothing at all. The SDK dropped such a body and raised a bare
`HTTP <code>`, or kept a nearly empty problem document where the body happened
to carry a `status`.

A consumer that classifies refusals and logs them at `INFO` could not tell
which layer had refused. The wire dump shows the body, but only when it was
switched on before the call, and it prints identifiers by design.

A consumer's log is where the excerpt ends up. An identifier that reaches it
cannot be recalled.

## Decision

### 1. Two text attributes on the base exception

`SmartbrokerApiError.response_content_type` and `response_excerpt` are
`Optional[str]`, set through keyword-only constructor arguments that default
to `None`, and never assigned afterwards. This follows `status_code`
([exposed-wire-status-and-final-attempt-over-cause-chains.md](exposed-wire-status-and-final-attempt-over-cause-chains.md)).

Both are `None` when a problem document was parsed and arrived as
`application/problem+json`, and when no error response of the API produced the
exception. Class selection and `problem_detail` are unchanged, so a framework
body keeps its nearly empty problem document and gets the excerpt as well.
`RetryExhaustedError` delegates neither: both are read from `last_error`.

> **Amended** (2027-01-01, #29): the login server's token and logout mapping
> fills both attributes too. It reads no problem document, so it fills them
> for every error response, `application/problem+json` included. The server's
> `error` and `error_description` still appear unmasked in `str(exc)`.

> **Amended** (2027-01-01, #30): `sbplus` prints both attributes beneath the
> HTTP status, only with a `-v` flag, as it does the status. Normal output
> stays short. For an exhausted retry they are those of `last_error`.

### 2. The excerpt fails closed

Only the top level of a JSON object is described. `timestamp`, `status`,
`error` and `path` show a value that passes the check for its field, and
`path` is reduced to its endpoint shape. Common vendor fields show their name
with `***`. Every other field is only counted, because a field name can itself
be an identifier. A body that is not a JSON object shows its kind and size.

The line is masked first and then cut at a fixed 2000 characters. The log body
limit does not apply: it can be lifted entirely, and a logging setting must
not change an exception.

### 3. The message names the content type only where it was bare

`HTTP <code>` becomes `HTTP <code> (<content type>)` when the facts are filled
and the content type is known. An existing log line then shows that something
else answered, with no change in the consumer. A message carrying the vendor's
own words stays as it is.

### 4. Building the exception never fails on a body

A body nested too deeply to decode counts as not JSON.

### 5. One module at the package root

`_response_excerpt.py` holds the rule, so there is one place to review it. The
path redactor moved from the transport package to the package root, so that
every import points one way.

## Rejected alternatives

- **A longer deny list.** Free text and every field not yet listed would pass
  it.
- **The wire dump's masking.** It prints the portfolio id inside `path`.
- **Showing text after pattern masking.** No pattern recognises a name or a
  short account number in free text.
- **One value object, or a dictionary excerpt.** A new public type, or a shape
  a consumer would come to depend on, for text meant for logs.
- **The excerpt in the message.** The message would carry a body into every
  place that prints an exception.
- **A `request_id` attribute.** No response header or body field that carries
  one is known. Adding it later is additive.

## Consequences

- A vendor's free-text reason in a body that is no problem document stays
  hidden. Reading it needs the wire dump.
- Code that compares a message with exactly `HTTP 400` no longer matches a
  response whose facts are filled and whose content type is known.
- The vendor's `title` and `detail` still appear unmasked in `str(exc)`, as
  before.
- Showing one more field later is a small addition. Hiding one that was shown
  would not undo the logs that already hold it.

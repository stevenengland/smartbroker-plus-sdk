# smartbroker-plus-sdk

[![Build](https://github.com/stevenengland/smartbroker-plus-sdk/actions/workflows/code_testing.yml/badge.svg)](https://github.com/stevenengland/smartbroker-plus-sdk/actions/workflows/code_testing.yml)
[![Python Versions](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13%20%7C%203.14-blue)](https://www.python.org)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://github.com/stevenengland/smartbroker-plus-sdk/blob/main/LICENSE)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](https://github.com/stevenengland/smartbroker-plus-sdk/pulls)

> *Typed Python SDK and CLI for the Smartbroker+ B2B API.*

> [!NOTE]
> **Version 1.0.** The public API follows semantic versioning. Breaking changes
> come only with a new major release. To upgrade from 0.x, read
> [docs/upgrading_to_1_0.md](https://github.com/stevenengland/smartbroker-plus-sdk/blob/main/docs/upgrading_to_1_0.md).
> This is an unofficial project. It is not affiliated with Smartbroker+.

## Features

- OAuth2 login with the Authorization Code and PKCE flow. The SDK implements
  RFC 7636 in full. It exchanges the code, refreshes the token and revokes it.
- The SDK records when the 30-day login session ends and gives you that time
  as `refresh_expires_at`. It warns you during the last seven days. See
  [docs/session_lifetime.md](https://github.com/stevenengland/smartbroker-plus-sdk/blob/main/docs/session_lifetime.md).
- `SmartbrokerClient` and `AsyncSmartbrokerClient` have the same resources
  and the same methods.
- The SDK covers every B2B resource: orders, order modifications, portfolios,
  positions, account transactions, market state, tradeability, cost report
  and profile.
- It is typed from end to end. It uses Pydantic v2 models throughout and ships
  `py.typed`.
- It maps HTTP problem details (RFC 9457) to a typed exception hierarchy.
- It runs on Python 3.11 and later.

## Installation

Python 3.11, 3.12, 3.13 and 3.14 are supported.

```bash
# The SDK alone
pip install smartbroker-plus-sdk

# The SDK plus the `sbplus` command-line interface
pip install 'smartbroker-plus-sdk[cli]'
```

The `sbplus` console script is registered either way. It needs the `cli`
extra to do anything. After an SDK-only installation it starts, finds Typer
and Rich missing, and tells you to run `pip install 'smartbroker-plus-sdk[cli]'`.

## Quick start

Your application does the browser part of the OAuth flow:

- It registers the redirect URI with the authorization server and serves it.
- It checks that the callback answers the request it sent.
- It decides where to keep the issued session.

The SDK does the rest. It exchanges the authorization code, refreshes the
access token and signs every request.

Three runnable examples show how. The test suite runs each one offline
against a fake server.

- [`examples/application_owned_pkce.py`](https://github.com/stevenengland/smartbroker-plus-sdk/blob/main/examples/application_owned_pkce.py)
  logs in. It builds the authorize URL and refuses a callback that does not
  answer it. Then it exchanges the code, stores the session and makes a first
  request.
- [`examples/sync_quickstart.py`](https://github.com/stevenengland/smartbroker-plus-sdk/blob/main/examples/sync_quickstart.py)
  restores that session in a later process. It writes back the pair that a
  refresh rotates, and reads with it.
- [`examples/async_quickstart.py`](https://github.com/stevenengland/smartbroker-plus-sdk/blob/main/examples/async_quickstart.py)
  does the same with `AsyncSmartbrokerClient`.

Leaving a `with` or `async with` block closes the HTTP client that the SDK
created. Code that cannot use one calls `close()` or `aclose()` instead. A
client you inject with `httpx_client=` stays yours to close.

### Sharing the token cache with `sbplus`

An application that writes its session into the token cache that `sbplus`
reads supplies an `IssuerBinding` when it creates the row. The binding names
the authorization server that issued the pair. It also names the alias that
`sbplus` shows the row by. To keep the binding through refreshes, the
application builds each new row with `renewed()` from the row it replaces.

`sbplus` refreshes a row only at the authorization server that the row
records. At logout, it ends the session of the row only at that server too.

A row written without the binding counts as a login that records no
authorization server. Every command refuses to use such a row.
`sbplus auth logout` removes it locally and does not end its server session.
Such rows keep appearing as long as an application writes them without the
binding.

```python
from smartbroker_plus_sdk import (
    CachedToken,
    Environment,
    FileTokenCache,
    IssuerBinding,
    resolve_cache_dir,
    resolve_environment,
)

endpoints = resolve_environment(Environment.SAND)
cache = FileTokenCache(resolve_cache_dir())
key = f"{endpoints.api_base_url}|{client_id}"

# After the authorization code exchange
row = CachedToken.from_token_response(
    client.exchange_authorization_code(code, redirect_uri, code_verifier),
    client_secret=client_secret,
    binding=IssuerBinding(endpoints.auth_url, alias="my-app"),
)
cache.save(key, row)

# After each refresh
row = row.renewed(client.refresh_access_token(), client_secret=client_secret)
cache.save(key, row)
```

`sbplus` allows one credential per named environment. The `environment` of a
binding claims that credential. So pass it only for the row that the CLI's
own `sbplus auth login
--env` writes, under the same key. Suppose an application row beside that
login named the environment too. That row would hold the credential. The
operator's next `sbplus auth
login --env sand` would then fail after the browser flow, or offer to
replace the row of the application.

Without the `environment`, as in the example above, the row reads as a login
at a custom authorization server. That server is its realm URL. `sbplus`
still refreshes the row and ends its session at that realm. For a custom
authorization server, pass its realm URL as the `issuer` in the same way.

The binding is stored as given. A row whose environment does not resolve to
its `issuer` counts as a row that records no authorization server.

## Error handling

All SDK errors extend `SmartbrokerApiError`:

```
SmartbrokerApiError           # every member has .status_code: the HTTP status of the response, or None
├── AuthenticationError       # HTTP 401: invalid or expired credentials
├── AuthorizationError        # HTTP 403: insufficient permissions
├── NotFoundError             # HTTP 404: the resource does not exist
├── ValidationError           # the caller's request was at fault. The fallback for 400/412
│   ├── OrderRejectedError    # messageKey: ORDER_REJECTED
│   ├── InsufficientBalanceError   # messageKey: INSUFFICIENT_BALANCE
│   └── BuyingPowerExceededError   # messageKey: BUYINGPOWER_EXCEEDED
├── PriceQueryFailedError     # messageKey: REQUEST_ERROR. No live price, cause unknown
├── ServerError               # HTTP 5xx: a failure on the vendor's server
├── RetryExhaustedError       # every retry attempt failed. .last_error is the error of the final attempt
├── NetworkError              # the request never reached a response
└── ResponseParseError        # the 2xx body was not JSON, or not the expected shape
```

Not every 400 is a `ValidationError`. A keyed refusal is classified by its
`messageKey` first. Only an unkeyed or unrecognised one falls back to the
status code. That is why `PriceQueryFailedError` sits beside
`ValidationError` and is not a subclass of it. A failed live-price query is
not a request the caller can correct. So `except ValidationError` will not
catch it. Catch it by name, or by `SmartbrokerApiError`.

A failure that the underlying HTTP client raises never reaches you as its own
type. Connect, timeout, protocol and proxy failures arrive as `NetworkError`.
A success body that cannot be parsed or validated arrives as
`ResponseParseError`. Both keep the original exception as `__cause__`.

```python
from smartbroker_plus_sdk.exceptions import SmartbrokerApiError, ValidationError

try:
    client.orders.place(...)
except ValidationError as e:
    print(f"Validation failed: {e}")
except SmartbrokerApiError as e:
    print(f"API error: {e}")
```

### Classifying a refusal

The typed classes above cover the refusals worth branching on by type. They
are deliberately not exhaustive. The vendor documents more `messageKey`
values than the SDK maps. Some refusals carry no key at all. To tell apart
what the classes do not separate, read `message_key` from the exception you
caught.

Catch `SmartbrokerApiError`. A handler for `ValidationError` alone is not
enough. A keyed refusal is classified by its key first. An unrecognised key
falls back to the class that its HTTP status implies. So an unmapped key on a
404 arrives as `NotFoundError`, and a handler for validation errors only
misses it.

```python
from smartbroker_plus_sdk.exceptions import SmartbrokerApiError

try:
    client.orders.calculate(...)
except SmartbrokerApiError as e:
    if e.message_key == "REQUEST_ERROR":
        print("No live price right now — the vendor asks you to retry")
    elif e.message_key is None:
        print(f"Keyless refusal: {e}")
    else:
        print(f"Refused with {e.message_key}")
```

`message_key` is `None` for a keyless refusal. It is also `None` for a
failure that never carried a problem body. So check it for `None` before you
compare it.

`message_key` tells you *which* refusal this was, and nothing more. The
vendor's own words about it stay on `problem_detail`. These are the title and
detail, the HTTP status and the field-level violations. Read all of them
there:

```python
from smartbroker_plus_sdk.exceptions import SmartbrokerApiError

try:
    client.orders.calculate(...)
except SmartbrokerApiError as e:
    if e.problem_detail is not None:
        print(e.problem_detail.detail)
```

### Reading how a failed call ended

Every exception carries `status_code`. It is the HTTP status of the response
that the exception was built from, or `None` when no response produced it.
It is the status on the wire. So a `ServerError` tells you which `5xx`
arrived, even when the body was a gateway page and no problem document.
`problem_detail.status` is what the body *claims*. Behind an intermediary the
two can differ. Both stay readable.

An error response of the API is not always a problem document. A layer in front
of the API may answer with its own body or with a gateway page. The exception
then keeps two more facts:

- `response_content_type` is the media type that came back, such as
  `application/json` or `text/html`. It is `None` when the response names no
  well-formed type.
- `response_excerpt` is one line about the body. It is `None` when the body is
  empty or was never read.

Both are `None` for a problem document that arrives as
`application/problem+json`. They are also `None` on an exception that no error
response produced.

The login server is the authorization server that issues your tokens. The SDK
reads no problem document from it. So an exception from a refused login, token
refresh or logout fills both facts for every error response,
`application/problem+json` included.

Some messages would be the bare `HTTP <code>`. When the facts are filled and
the content type is known, such a message reads `HTTP <code> (<content type>)`.
So code that compares a message with exactly `HTTP 400` no longer matches it.

The excerpt shows only what is known to be safe. For a framework's default
error body it looks like this:

```text
{"timestamp": "2026-12-09T08:15:04.123+00:00", "status": 400, "error": "Bad Request", "path": "/b2b/api/v1/portfolios/{id}/orders/{id}"}
```

- `timestamp`, `status`, `error` and `path` show their value when it passes a
  check. The `path` keeps only the shape of the endpoint.
- Common vendor fields such as `message` or `detail` show their name, with
  `***` as the value.
- Other fields are only counted, as `"other_fields": N`.
- A body that is not a JSON object shows its kind and size, such as
  `<not JSON, 137 bytes>`.

A long excerpt is cut after 2000 characters. The excerpt is text for your logs.
Do not parse it. A `title` or `detail` from the vendor can still appear
unmasked in `str(exc)`. So can the `error` and `error_description` of the login
server.

`GET` requests are retried on a `ServerError` or a retryable `NetworkError`.
When the retries run out, the SDK raises `RetryExhaustedError`. Its
`last_error` is the exception that the final attempt raised. It is always
present, and it is the same object as `__cause__`:

```python
from smartbroker_plus_sdk.exceptions import (
    NetworkError,
    RetryExhaustedError,
    ServerError,
)

try:
    client.marketstate.get_crypto_prices(...)
except RetryExhaustedError as exhausted:
    final = exhausted.last_error
    if isinstance(final, ServerError):
        print(f"The vendor faulted on the last attempt: HTTP {final.status_code}")
    elif isinstance(final, NetworkError):
        print("The last attempt never got an answer")
```

`RetryExhaustedError` delegates nothing. Its own `status_code` is `None`, and
its `message_key`, `problem_detail`, `response_content_type` and
`response_excerpt` are empty. Read all of them from `last_error`. Only the final attempt is kept. Requests with any other method
are not retried. Such a request raises its `ServerError` or `NetworkError`
directly, and you read `status_code` from it the same way.

`ServerError` does not stand for every `5xx` response. A keyed refusal is
classified by its `messageKey` first. So a `5xx` that carries a mapped key
arrives as the class of that key. A `5xx` from the token endpoint arrives as
`ServerError` like a `5xx` from any other endpoint, unless its body says
`invalid_grant`. Carrying the status changes neither which class is raised
nor which failures are retried. To ask whether the answer was a `5xx`, read
`status_code` and not the class.

Only the request itself is retried. A failure while resolving auth is raised
once and never replayed by the transport. A bearer refresh that meets a `5xx`
or times out is one example.

## CLI quick start

Install the package and run the CLI with `sbplus`:

```bash
# 1. Set credentials, or use the environment variables in the table below
export SMARTBROKER_CLIENT_ID=my-client-id
export SMARTBROKER_CLIENT_SECRET=my-client-secret  # or enter at the prompt

# 2. Log in. It asks for the environment (sand/prod), then opens the browser for the PKCE flow
sbplus auth login
# > Environment [sand/prod] (prod): prod
# > Credentials will be stored at ~/.cache/smartbroker-plus/tokens.json. Continue? [Y/n]:

# 3. Check status and browse data
sbplus auth status
sbplus portfolios list
sbplus orders list --portfolio <portfolioId>

# 4. Log out. It ends the session at the server the login records, then removes the cached tokens
sbplus auth logout
```

The login waits up to five minutes for the browser to return. That is long
enough to type your credentials and approve the login in the app.

`sbplus auth logout` removes the active credential. `sbplus auth logout <alias>`
removes the credential with that alias. With `--all`, it removes all of them.

For each credential it removes whose cached login records its authorization
server, it also ends the server-side session. The next `sbplus auth login`
then starts a fresh session. Each is revoked at the authorization server it
logged in to, with its own cached client secret.

The logout exits `2` before anything is revoked or removed in two cases:

- An `--env` or `--auth-base-url`, or its variable, names another server than
  one of those credentials.
- A `--client-secret` or `SMARTBROKER_CLIENT_SECRET` differs from the cached
  secret of one of those credentials.

If the server refuses, or a credential cannot be revoked, the command says so
on stderr. It removes the credential locally anyway.

After upgrading from a release that did not yet store the authorization server
with each cached login, every existing CLI login needs one fresh
`sbplus auth login`. This holds even for a login whose token is still valid.
The cached token and client secret of such a login could otherwise be sent to
a server other than the one that issued them. So they are no longer used:

- `sbplus auth status` shows the credential as `LOGIN REQUIRED`. When it
  shows one credential, it also shows the login command to run.
  `sbplus auth status --all` shows the state only.
- API commands and `sbplus auth refresh` exit `2` with the same command
  before they send anything.
- `sbplus auth logout` removes the credential locally without a request. So
  its server session may still be open.

The fresh login asks for the client secret, or takes `--client-secret`. It
does not reuse the cached one.
[Troubleshooting](https://github.com/stevenengland/smartbroker-plus-sdk/blob/main/docs/troubleshooting.md#no-authorization-server-is-stored-with-the-cached-login-of-)
explains how to end the old server session.

A client secret belongs to the credential it was logged in with.
`sbplus auth login` binds a supplied secret only when it authenticates for
the credential it names. That is a credential named with `--env`, or a new
one. The login binds the secret after a browser login, or after the
authorization server accepted a refresh made with it. A login that finds the
session still valid changes nothing. A credential picked from the login list
keeps its cached secret.

After you rotate the secret at the provider, put the new one in
`SMARTBROKER_CLIENT_SECRET`. Then bind it with
`sbplus auth refresh <alias> --rotate-client-secret`. The refresh sends the
secret to the authorization server of the credential. It saves the secret
only once the server accepts it. Until then, every other command that
authenticates refuses the new secret and does not send it. `auth status`,
`auth list` and `auth use` send nothing and ignore it.

If the rotation fails because the session has ended, the old secret stays
bound. Then run `sbplus auth logout <alias>` with `SMARTBROKER_CLIENT_SECRET`
unset, and log in again with the new secret.

A refresh never undoes tokens that another command saved meanwhile, unless
it binds a new secret. Three commands can wait for their own tokens while
another command replaces the tokens of the credential:

- `sbplus auth refresh` without `--rotate-client-secret`
- the refresh of a data command
- an `sbplus auth login` that reuses the cached secret

In that case the newer state is kept. `auth refresh` and `auth login` exit
`0` and say so on stderr. They do not report their own tokens as saved.

`sbplus auth refresh --rotate-client-secret` binds the secret. So does an
`sbplus auth login` that is given the secret or prompts for it. These two
replace the newer tokens.

If a logout ran meanwhile, none of these commands brings the credential back,
because nothing is cached any more. `auth refresh` and `auth login` exit `2`
and name the login that starts over. `auth refresh --rotate-client-secret`
also says that the new secret was not saved. A data command has already done
its work by then and keeps its exit code.

These guarantees need a cache directory on a filesystem that supports file
locks. Where it does not, every command warns once on stderr. Two commands
that write at once may then drop each other's update.

A login session ends 30 days after the login that opened it. Refreshing does
not extend it. `sbplus auth status` shows when it ends. In the last seven
days, every command prints a reminder on stderr. After the end, commands exit
`11`. See [docs/session_lifetime.md](https://github.com/stevenengland/smartbroker-plus-sdk/blob/main/docs/session_lifetime.md).

Use `--output` (or `-o`) to change the format: `table`, `wide`, `detail` or
`json`. `table` is the default on a terminal. When stdout is redirected or
piped, the format becomes `json` automatically, unless `-o` says otherwise.
JSON is highlighted on a terminal and plain everywhere else. A pipe or a file
never receives colour codes, even with `FORCE_COLOR` set. `--output` is a
global option, so it goes before the subcommand.

Scope `orders list` to a single account with `--account`. Its environment
variable is `SMARTBROKER_ACCOUNT`. Add `--with-partial-executions` to receive
the richer V2 listing, whose entries carry partial-execution summaries:

```bash
sbplus orders list --portfolio <portfolioId> --account <accountId> --with-partial-executions
```

Increase log verbosity with `-v` (info), `-vv` (debug, a full dump of the
HTTP wire) or `-vvv` (trace). Setting `SBP_LOG=info|debug|trace` turns on the
same logs without flags. See [docs/logging.md](https://github.com/stevenengland/smartbroker-plus-sdk/blob/main/docs/logging.md).

With any of these flags, a failed command also shows what came back. It prints
the HTTP status, the content type and the excerpt, each only when it is known.
`SBP_LOG` alone does not add these lines. See
[Reading how a failed call ended](https://github.com/stevenengland/smartbroker-plus-sdk/blob/main/README.md#reading-how-a-failed-call-ended).

### Placing an order

The `orders calculate` → `orders place` pipeline shows the fees before you
commit to the order. The login session authorises the order. There is no
separate second-factor step.

```bash
# 1. Preview the order and capture the calc response
sbplus -o json orders calculate \
  --portfolio <portfolioId> \
  --isin US0378331005 \
  --exchange EDG \
  --direction buy \
  --units 1 > calc.json

# 2. Review fees, then place (prompts for confirmation)
sbplus orders place --portfolio <portfolioId> --order-data-file calc.json
# About to place: BUY 1.0 US0378331005 @ EDG MARKET. Proceed? [y/N]:

# One-liner via stdin (--yes skips the prompt)
sbplus -o json orders calculate --portfolio <portfolioId> --isin US0378331005 \
  --exchange EDG --direction buy --units 1 \
  | sbplus orders place --portfolio <portfolioId> --order-data-file - --yes
```

### Environment variables

| Variable | Flag | Description |
|---|---|---|
| `SMARTBROKER_BASE_URL` | `--base-url` | API base URL |
| `SMARTBROKER_ENV` | `--env` | Deployment environment (`sand` or `prod`) that `sbplus auth login` logs in to. API commands and `sbplus auth logout`, `auth refresh` and `auth status` exit `2` when it names another environment than their credential's. `auth status --all`, `auth list` and `auth use` do not check it. With `--auth-base-url`, the authorization server is the one that `--auth-base-url` names. |
| `SMARTBROKER_AUTH_BASE_URL` | `--auth-base-url` | Custom authorization server that `sbplus auth login` logs in to, in place of the one that `--env` names. When both are given, the authorization server is the one that `--auth-base-url` names. API commands and `sbplus auth logout`, `auth refresh` and `auth status` exit `2` when it names another server than their credential's. `auth status --all`, `auth list` and `auth use` do not check it. |
| `SMARTBROKER_CLIENT_ID` | `--client-id` | OAuth2 client ID |
| `SMARTBROKER_CLIENT_SECRET` | `--client-secret` | OAuth2 client secret. Only two commands bind it to a credential. One is `sbplus auth login`, when it authenticates for the credential it names. A still-valid session changes nothing. The other is `sbplus auth refresh --rotate-client-secret`. Every other command that authenticates uses the cached secret of the credential. It exits `2` when this secret differs from the cached one, or when the credential has none. `auth status`, `auth list` and `auth use` send nothing and ignore it. |
| `SMARTBROKER_REDIRECT_URI` | `--redirect-uri` | OAuth2 redirect URI. It defaults to the loopback URI registered for the environment: `http://127.0.0.1:8765/callback` for `sand` and `http://127.0.0.1:9442/reachme` for `prod`. |
| `SMARTBROKER_CACHE_DIR` | `--cache-dir` | Token cache directory |
| `SMARTBROKER_OUTPUT` | `--output` / `-o` | Default output format (`table`, `wide`, `detail`, `json`) |
| `SMARTBROKER_TIMEOUT` | `--timeout` | HTTP request timeout in seconds. The default is 30. |
| `SMARTBROKER_PORTFOLIO` | `--portfolio` | Default portfolio identifier |
| `SMARTBROKER_ACCOUNT` | `--account` | Default account number |
| `SMARTBROKER_EXCHANGE` | `--exchange` | Default exchange (Coperitus code) |
| `SMARTBROKER_PAGE_SIZE` | `--page-size` | Default page size for list commands |
| `SMARTBROKER_NON_INTERACTIVE` | `--non-interactive` | Disables interactive prompts. A missing value fails instead of being asked for. An ended session exits `11` instead of opening a browser to log in again. An explicit `sbplus auth login` still opens one. |

Each environment variable name mirrors its flag. Drop the leading dashes, use
upper case, replace `-` with `_`, and add the prefix `SMARTBROKER_`. For
example, `--page-size` becomes `SMARTBROKER_PAGE_SIZE`.

An explicit flag overrides the environment variable. When neither is given
and the option is required, the CLI reports the standard missing-parameter
error.

When the portfolio in an order confirmation prompt comes from
`SMARTBROKER_PORTFOLIO`, the prompt adds the variable name. That makes the
source of the value clear:

```text
Portfolio: <portfolioId>  [env: SMARTBROKER_PORTFOLIO]
Account:   <accountNumber>
```

A value given with `--portfolio` shows no annotation. The account line comes
from the payload of the calculate response, never from `SMARTBROKER_ACCOUNT`.
So it carries no `[env: ...]` annotation in the place/modify flow.

### Exit codes

| Code | Meaning |
|------|---------|
| `0` | Success |
| `1` | General error or unexpected exception |
| `2` | Usage, configuration, authentication or authorization error. This includes a bad `--order-data-file` payload. |
| `3` | Resource not found |
| `4` | Validation error |
| `5` | Server error |
| `6` | Retired in 1.0. Never reassigned. |
| `7` | Retry limit exhausted |
| `8` | Network failure. The request never reached a response. |
| `9` | Response body could not be parsed or validated |
| `10` | Price query failed. No live price was available. |
| `11` | Session expired. Run `sbplus auth logout`, then `sbplus auth login`. |
| `130` | Interrupted (Ctrl-C) |

### Driving the CLI from an AI agent

`skills/sbplus/` is an [Agent Skill](https://code.claude.com/docs/en/skills).
It orients a coding agent around `sbplus`. It keeps account numbers, IBANs,
portfolio ids and holder names out of the agent's conversation transcript.
Install it into the configuration directory of an agent with
[`vercel-labs/skills`](https://github.com/vercel-labs/skills):

```bash
npx skills add stevenengland/smartbroker-plus-sdk
```

The skill ships `redact.py`, a filter that uses only the standard library.
The agent pipes every invocation through it:

```bash
sbplus -o json portfolios list 2>/tmp/sbplus.err | python3 redact.py
```

The skill is guidance. It is no sandbox. The CLI itself is unchanged. An
agent that ignores the skill can still print whatever the API returns. Give
agents the portfolio and account through `SMARTBROKER_PORTFOLIO` and
`SMARTBROKER_ACCOUNT`. Then they never need to read an identifier out of a
response. See [`skills/sbplus/SKILL.md`](https://github.com/stevenengland/smartbroker-plus-sdk/blob/main/skills/sbplus/SKILL.md).

## Troubleshooting

See [docs/troubleshooting.md](https://github.com/stevenengland/smartbroker-plus-sdk/blob/main/docs/troubleshooting.md) for common problems.

When you report a bug, include the output of `sbplus --version`. It shows the
installed version, the Python runtime and the platform. It carries no
identifiers.

## Changelog

See [CHANGELOG.md](https://github.com/stevenengland/smartbroker-plus-sdk/blob/main/CHANGELOG.md).

## Development

See [docs/development.md](https://github.com/stevenengland/smartbroker-plus-sdk/blob/main/docs/development.md) for the full development guide.

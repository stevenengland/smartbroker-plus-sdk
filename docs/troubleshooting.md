# Troubleshooting

Common problems when you use the Smartbroker+ Python SDK.

---

## Stale refresh token (`invalid_grant`)

### Symptom

`AuthenticationError: invalid_grant` is raised when you call any authenticated
resource after a period of inactivity.

### Cause

The refresh token ends with the login session. That is 30 days after the
login that opened it, whatever the refreshes in between. Once that end has
passed, the token endpoint rejects the token with `invalid_grant`. The SDK
raises this as `SessionInvalidError`, a subclass of `AuthenticationError`.
The CLI reports it as exit code 11. The server can also end the session
earlier. The same rejection happens when one refresh token is used twice,
because some IdP configurations are single-use.

`client.refresh_expires_at` tells you the end in advance. The SDK logs a
`WARNING` in the last seven days. Logging in again inside the still-open
browser session keeps the old end date. So log out first. See
[`session_lifetime.md`](session_lifetime.md).

### Fix

1. Catch `AuthenticationError` and restart the authorization flow.
2. Run the PKCE authentication again and call
   `client.exchange_authorization_code(...)` to get a fresh token pair.

```python
from smartbroker_plus_sdk.exceptions import AuthenticationError

try:
    orders = client.orders.list(portfolio_id="...")
except AuthenticationError:
    # Restart the PKCE flow and retry once
    client.exchange_authorization_code(code=..., redirect_uri=..., code_verifier=...)
    orders = client.orders.list(portfolio_id="...")
```

---

## "No authorization server is stored with the cached login of …"

### Symptom

After an upgrade, `sbplus auth refresh` or a data command exits with code 2
and this configuration error. It does so before it sends any request. For a
credential without preferences, the error reads "No authorization server is
stored for this credential. Neither the cached login of … nor its preferences
name one …". `sbplus auth status` shows the credential as `LOGIN REQUIRED`.

### Cause

The cached login was written by a release that kept the issuing authorization
server only in the preferences file. A failed or interrupted re-login could
leave that file describing another server. The CLI now sends a cached token
and client secret only to the server that its own token row records. Such a
row records none. Every CLI login cached before this change is in that state.
So each one needs one fresh `sbplus auth login` after upgrading, even while
its token is still valid.

### Fix

Run the login command that the message names. Examples are
`sbplus auth login --env sand` (or `prod`) and
`sbplus --auth-base-url <url> auth login`.

The `sbplus auth login` picker does not offer a credential whose preferences
are missing as well. The message then names its base URL and client ID, as in
`sbplus --base-url <url> --client-id <id> auth login`. That login asks for the
environment of the credential.

The login starts a fresh browser flow. It asks for the client secret, or takes
`--client-secret`. It does not reuse the cached one.

`sbplus auth logout` removes such a credential locally without contacting a
server, and says so. No request was sent to end its server session, so it may
still be open. To end it:

1. Run the login that the note names, in the browser session that the old
   login opened. That login then joins the old session.
2. Run `sbplus auth logout`.
3. Log in again for a new session.

A login in another browser profile, or as another customer, joins a different
session. The old one then runs on until its end. The login that the note names
reaches the server that the preferences of the credential name. A failed or
interrupted re-login may have left those preferences describing another
server than the one the old login used. Only at that server do these steps
end the old session. Nothing cached records which server that was.

---

## Clock skew (JWT `exp` / `nbf` validation failures)

### Symptom

`AuthenticationError` with a message that mentions `Token is not yet valid` or
`Token has expired`, right after a fresh token exchange.

### Cause

The token endpoint signs JWTs with timestamps from its own clock. The host
clock may be skewed by more than the tolerance of the IdP, which is typically
30 to 60 s. Then the token validation of the SDK rejects tokens that are
otherwise valid.

### Fix

1. Synchronise the host clock with an NTP server.

```bash
# Linux
sudo timedatectl set-ntp true

# macOS
sudo sntp -sS time.apple.com
```

2. In a container, make sure that the container clock is synchronised with the
   host.

---

## Invalid ISIN or exchange name

### Symptom

`ValidationError` or `NotFoundError` when you submit orders that name a
specific instrument or exchange.

### Cause

The Smartbroker+ API uses its internal `coperitusNaming` values as exchange
identifiers. It does not use ISIN suffixes or MIC codes. A human-readable
exchange name fails validation.

### Fix

1. Look up valid `coperitusNaming` values in the vendor's B2B API
   documentation, section *Exchange mapping*.
2. Put the resolved identifier on the `OrderRequest` that you hand to
   `calculate`. The exchange travels on the request and not on `place`.
   `place` takes the calculated order that `calculate` returned, unchanged.

```python
from smartbroker_plus_sdk import OrderDirection, OrderModel, OrderRequest

request = OrderRequest(
    direction=OrderDirection.BUY,
    isin="US0378331005",
    exchange="xetra",  # coperitusNaming value, not "XETRA" and not a MIC code
    model=OrderModel.MARKET,
    units=1,
)
calculated = client.orders.calculate(portfolio_id="...", request=request)
client.orders.place(portfolio_id="...", order_data=calculated.order_data)
```

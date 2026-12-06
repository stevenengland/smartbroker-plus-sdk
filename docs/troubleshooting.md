# Troubleshooting

Common gotchas when using the Smartbroker+ Python SDK.

---

## Stale Refresh Token (`invalid_grant`)

**Symptom:** `AuthenticationError: invalid_grant` is raised when calling any authenticated resource after a period of inactivity.

**Cause:** The refresh token ends with the login session: 30 days after the login that opened it, whatever the refreshes in between. Once that end has passed the token endpoint rejects it with `invalid_grant`, which the SDK raises as `SessionInvalidError` (a subclass of `AuthenticationError`) and the CLI reports as exit code 11. The server can also end the session earlier, and the same rejection happens when one refresh token is used twice (some IdP configurations are single-use).

`client.refresh_expires_at` tells you the end in advance, and the SDK logs a `WARNING` in the last seven days. Logging in again inside the still-open browser session keeps the old end date; log out first. See [`session_lifetime.md`](session_lifetime.md).

**Fix:**

1. Catch `AuthenticationError` and restart the authorization flow.
2. Re-run PKCE authentication and call `client.exchange_authorization_code(...)` to obtain a fresh token pair.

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

**Symptom:** after an upgrade, `sbplus auth refresh` or a data command exits with code 2 and this configuration error before sending any request (for a credential without preferences: "No authorization server is stored for this credential. Neither the cached login of … nor its preferences name one …"). `sbplus auth status` shows the credential as `LOGIN REQUIRED`.

**Cause:** the cached login was written by a release that kept the issuing authorization server only in the preferences file, which a failed or interrupted re-login could leave describing another server. The CLI now sends a cached token and client secret only to the server its own token row records, and such a row records none. Every CLI login cached before this change is in that state, so each one needs one fresh `sbplus auth login` after upgrading, even while its token is still valid.

**Fix:** run the login command the message names, for example `sbplus auth login --env sand` (or `prod`) or `sbplus --auth-base-url <url> auth login`. A credential whose preferences are missing as well is not offered by the `sbplus auth login` picker; the message then names its base URL and client ID, as in `sbplus --base-url <url> --client-id <id> auth login`, which asks for its environment. The login starts a fresh browser flow and asks for the client secret (or takes `--client-secret`) rather than reusing the cached one. `sbplus auth logout` removes such a credential locally without contacting a server, and says so: no request was sent to end its server session, so it may still be open. To end it, run the login the note names in the browser session the old login opened, so that it joins that session, then `sbplus auth logout`, then log in again for a new session. A login in another browser profile, or as another customer, joins a different session, and the old one runs on until its end. The login the note names reaches the server the credential's preferences name, which a failed or interrupted re-login may have left describing another server than the one the old login used; only at that server do these steps end the old session, and nothing cached records which server that was.

---

## Clock Skew (JWT `exp` / `nbf` Validation Failures)

**Symptom:** `AuthenticationError` with a message referencing `Token is not yet valid` or `Token has expired`, immediately after a fresh token exchange.

**Cause:** The token endpoint signs JWTs with timestamps based on its own clock. If the host machine's clock is skewed by more than the IdP's tolerance (typically 30–60 s), the SDK's token validation rejects otherwise valid tokens.

**Fix:**

1. Synchronise the host clock with an NTP server.

```bash
# Linux
sudo timedatectl set-ntp true

# macOS
sudo sntp -sS time.apple.com
```

2. In a container environment ensure the container clock is synchronized with the host.

---

## Invalid ISIN or Exchange Name

**Symptom:** `ValidationError` or `NotFoundError` when submitting orders referencing a specific instrument or exchange.

**Cause:** The Smartbroker+ API uses its internal `coperitusNaming` values for exchange identifiers, not ISIN suffixes or MIC codes. Sending a human-readable exchange name results in a validation failure.

**Fix:**

1. Look up valid `coperitusNaming` values in the vendor's B2B API documentation, section *Exchange mapping*.
2. Use the resolved identifier on the `OrderRequest` you hand to `calculate`.
   The exchange travels on the request, not on `place`: `place` takes the
   calculated order that `calculate` returned, unchanged.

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

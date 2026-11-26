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

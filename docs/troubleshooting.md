# Troubleshooting

Common gotchas when using the Smartbroker+ Python SDK.

---

## Stale Refresh Token (`invalid_grant`)

**Symptom:** `AuthenticationError: invalid_grant` is raised when calling any authenticated resource after a period of inactivity.

**Cause:** OAuth2 refresh tokens have a limited lifetime. Once expired the token endpoint rejects them with `invalid_grant`. This also happens when the same refresh token is used more than once (some IdP configurations are single-use).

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

## Missing `X-2fa-Token` Header

**Symptom:** `TwoFactorError` or HTTP 403 / `2FA_REQUIRED` when placing or modifying orders.

**Cause:** Order-modifying endpoints require a second-factor token injected as the `X-2fa-Token` request header. Calling these endpoints without a valid 2FA token is rejected by the API.

**Fix:** Install a `TwoFactorTokenSource` on the client. The source owns the
token's whole lifecycle — it serves a cached approved token, refreshes one that
is about to go stale, and mints a fresh one (with a device approval) when there
is nothing usable to refresh. The guarded transport then adds the header to
every write call; no write method takes a token argument.

```python
from smartbroker_plus_sdk import (
    FileTokenCache,
    TwoFactorClient,
    TwoFactorTokenSource,
    resolve_cache_dir,
)

source = TwoFactorTokenSource(
    client=TwoFactorClient(...),
    cache=FileTokenCache(resolve_cache_dir()),
    cache_key=f"{base_url}|{client_id}",
)
client.set_two_factor_source(source.get)
client.orders.place(...)
```

The cache key decides which cached token the source serves. `sbplus` stores its
entries under `{base_url}|{client_id}` — the alias you gave the credential is
deliberately not part of it — so a source that wants the token
`sbplus auth 2fa create` approved has to use that same string. Any other key,
including a friendly profile name, addresses a different row and mints a fresh
token (with a fresh device approval) instead.

See [two_factor_tokens.md](two_factor_tokens.md) for the cache-first branches,
forced refreshes and the async twin.

---

## 2FA Token Stuck in `PENDING` Status

**Symptom:** The 2FA token never transitions from `PENDING` to `APPROVED`; the SDK keeps polling until `RetryExhaustedError` is raised.

**Cause:** The Smartbroker+ mobile app did not receive or display the push notification. This can happen when the app is in the background, push permissions are revoked, or the device has no internet access.

**Fix:**

1. Ensure the Smartbroker+ app is open and has a network connection.
2. Check that push notifications are enabled for the app in device settings.
3. If the notification has already expired, re-initiate 2FA to generate a new token.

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

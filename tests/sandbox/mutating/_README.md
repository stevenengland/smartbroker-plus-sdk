# Mutating Tier — Sandbox Design Doc

> **Status: deferred.** Not implemented in this PRD; blocked on machine-2FA path.
> See §5 for details.

---

## 1. Resource scope

The mutating tier covers endpoints that place, amend, or cancel orders.
All three require an `X-2FA-TOKEN` header (§3).

| SDK name | HTTP method + path |
|---|---|
| `orders.create` | `POST /b2b/api/v1/portfolios/{portfolioId}/orders/create/basic` |
| `orders.modify` | `POST /b2b/api/v1/portfolios/{portfolioId}/orders/{orderId}/modify` |
| `orders.delete` | `DELETE /b2b/api/v1/portfolios/{portfolioId}/orders/{orderNumber}` |

`orders.delete` cancels the order (Swagger operationId: `cancelOrder`).

---

## 2. Isolation strategy

**Dedicated test portfolio.** Mutating tests MUST use a portfolio whose
`portfolioId` is reserved exclusively for CI automation — never the
developer's personal or production portfolio. The portfolio ID is stored in
`SB_SANDBOX_MUTATING_PORTFOLIO_ID`.

**Test data namespacing.** Each test run is identified by a short
`SB_SANDBOX_RUN_ID` (e.g. a timestamp or short UUID injected at fixture
setup). Any order placed during a test SHOULD include a traceable reference
(e.g. a client order reference containing `SB_SANDBOX_RUN_ID`) so stale
test orders can be identified and cleaned up in isolation.

**Cleanup ordering.** Teardown runs in reverse creation order:
1. Cancel any open orders placed by the test (`orders.delete`).
2. Assert the portfolio is back to its pre-test open-order count.
3. Do not delete positions; position cleanup is out of scope here.

Cleanup failures MUST be logged but MUST NOT suppress the original test
failure.

---

## 3. 2FA flow

All three mutating endpoints require an `X-2FA-TOKEN` header. The token is
minted via the token service (sandbox base: `https://api.sand.paas.winning.wocio.de`).

### 3.1 Create a token

```
POST /token-service/api/v1/
Authorization: Bearer {access_token}
```

Typical responses:
- **200** — token created; a push notification is sent to all verified devices.
  Body: `{"id": "<uuid>", "status": "PENDING", ...}`
- **418** — a bound device was supplied via `X-DEVICE-ID`; the caller must
  sign the transaction immediately.

### 3.2 Poll for approval

```
GET /token-service/api/v1/{id}/status
Authorization: Bearer {access_token}
```

Poll until `{"status": "APPROVED"}` (or `"PENDING"` while waiting).
A push notification is delivered to the registered device; the device owner
must tap "Approve" in the Smartbroker+ app.

Recommended poll: 5-second interval, 60-second timeout.

### 3.3 Use the token

Once status is `APPROVED`, pass the token `id` as the `X-2fa-Token` header
in the mutating request:

```
POST /b2b/api/v1/portfolios/{portfolioId}/orders/create/basic
X-API-KEY: {api_key}
X-2fa-Token: {token_id}
Content-Type: application/json
```

Tokens expire; the `exp` field in the creation response gives the Unix
timestamp. Refresh via `PATCH /token-service/api/v1/{id}` before expiry if
needed within a long-running test fixture.

---

## 4. Rollback / cleanup

| Scenario | Cleanup action |
|---|---|
| Order placed, test passes | Cancel order via `orders.delete` in teardown. |
| Order placed, test fails | Same teardown path; pytest fixture ensures cleanup on failure. |
| Order create fails | No open order exists; no cleanup needed. |
| Modify leaves order in unknown state | Cancel the order; treat as a test failure. |
| Sandbox portfolio drifts (unexpected open orders) | Manual cleanup via the sandbox UI or a one-off `orders.delete` script. |

Cleanup MUST be idempotent: cancelling an already-cancelled order SHOULD be
handled by catching the 404 response and proceeding silently.

---

## 5. Deferral note

**Not implemented in this PRD; blocked on machine-2FA path.**

The sandbox realm requires an `X-2fa-Token` minted via a human push-approval
step on a registered device. This step is not automatable in CI without a
dedicated machine-2FA path (a service account device that can approve
transactions programmatically). Until that path is available, no test files
are placed in this directory.

When the machine-2FA path is available, a follow-up PRD should:
1. Implement the `POST /token-service/api/v1/` + polling helper as a shared
   pytest fixture in `tests/sandbox/conftest.py`.
2. Add `test_orders_create.py`, `test_orders_modify.py`,
   `test_orders_delete.py` under this directory following the naming
   convention from the PRD conventions.
3. Wire the `mutating` tier into `tools/tests.py --sandbox=mutating`.

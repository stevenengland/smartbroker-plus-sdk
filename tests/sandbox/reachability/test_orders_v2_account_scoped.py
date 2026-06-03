"""Reachability: does a V2 *account-scoped* order-list endpoint exist?

The vendor 2026-05 change note says V2 order-list endpoints were added
"by portfolio and account ID". Yet ``list_orders_path`` deliberately
raises ``ValueError`` when ``include_partial_executions=True`` is paired
with an account number, declaring "no V2 account-scoped endpoint", so the
SDK will never *build* the path.

This probe settles the question empirically. It bypasses the SDK guard by
issuing the path as a raw ``httpx`` request authorized with the public
bearer, and asserts on the observed HTTP status:

* **200** proves an SDK gap — the endpoint serves a list and the guard is
  wrong. This is the observed outcome; see below.
* **404** would vindicate the guard — the surface genuinely does not exist.

Observed reality (sandbox, 2026-06): the endpoint **exists and returns
200** with the V2 order-list structure
(``items`` + ``partialExecutionSummaries``). Two details matter, both
documented by the Bruno collection's "Get … Orders With AccountNo V2"
requests and confirmed live here:

* the account segment is the **securities** account number
  (``Portfolio.security_accounts[].account_number``), *not* the cash
  settlement account — passing the cash account yields a downstream 400;
* the ``orderDirection`` query parameter is **required** — omitting it
  yields the same generic 400, regardless of account.

The probe therefore exercises the correct request shape and asserts the
endpoint is reachable, making the ``list_orders_path`` guard a genuine
SDK gap. Per PRD #480 ``## Out of Scope``, this slice records the finding
only — removing the guard and wiring the path is follow-up owned by #456.
"""

from __future__ import annotations

import os

import httpx
import pytest

from smartbroker_plus_sdk import (
    OrderDirectionFilter,
    OrderStateScope,
    SmartbrokerClient,
)


def test_v2_account_scoped_order_list_exists(
    sandbox_client: SmartbrokerClient,
    sandbox_portfolio_id: str,
    sandbox_security_account_id: str,
) -> None:
    base_url = os.environ.get("SB_SANDBOX_BASE_URL", "")
    if not base_url:
        pytest.skip("SB_SANDBOX_BASE_URL not set")

    scope = OrderStateScope.OPEN.value
    url = (
        f"{base_url.rstrip('/')}/b2b/api/v2/portfolios/{sandbox_portfolio_id}"
        f"/account/{sandbox_security_account_id}/orders/{scope}"
    )
    token = sandbox_client.get_valid_access_token()

    response = httpx.get(
        url,
        headers={"Authorization": f"Bearer {token}"},
        params={"orderDirection": OrderDirectionFilter.ALL.value},
        timeout=30.0,
    )

    assert response.status_code == 200, (
        "V2 account-scoped order list did not return 200 "
        f"(got {response.status_code}: {response.text[:200]!r}). A non-200 "
        "would mean the endpoint regressed or never existed; the documented "
        "finding (#456) is that it is reachable."
    )
    body = response.json()
    assert "items" in body and "partialExecutionSummaries" in body, (
        "200 response lacks the V2 order-list shape "
        "(expected 'items' and 'partialExecutionSummaries' keys); "
        f"got keys {sorted(body)}"
    )

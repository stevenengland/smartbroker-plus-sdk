"""Reachability: does a V2 *account-scoped* order-list endpoint exist?

The vendor 2026-05 change note says V2 order-list endpoints were added
"by portfolio and account ID". Yet ``list_orders_path`` deliberately
raises ``ValueError`` when ``include_partial_executions=True`` is paired
with an account number, declaring "no V2 account-scoped endpoint", so the
SDK will never *build* the path.

This probe settles the question empirically. It bypasses the SDK guard by
issuing the path through the shared ``sandbox_raw_get`` transport, and
asserts on the observed HTTP status:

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

from smartbroker_plus_sdk import (
    OrderDirectionFilter,
    OrderStateScope,
)
from tests.sandbox._raw_probe import (  # private-import-allow: test-suite-internal helper
    RawGet,
    describe,
)

_PATH = "/b2b/api/v2/portfolios/{portfolio_id}/account/{account_number}/orders/{scope}"


def test_v2_account_scoped_order_list_exists(
    sandbox_raw_get: RawGet,
    sandbox_portfolio_id: str,
    sandbox_security_account_id: str,
) -> None:
    path = _PATH.format(
        portfolio_id=sandbox_portfolio_id,
        account_number=sandbox_security_account_id,
        scope=OrderStateScope.OPEN.value,
    )

    response = sandbox_raw_get(path, orderDirection=OrderDirectionFilter.ALL.value)

    assert response.status_code == 200, (
        f"V2 account-scoped order list did not return 200 ({describe(response)}). "
        "A non-200 would mean the endpoint regressed or never existed; the "
        "documented finding (#456) is that it is reachable."
    )
    body = response.json()
    assert "items" in body and "partialExecutionSummaries" in body, (
        "200 response lacks the V2 order-list shape "
        "(expected 'items' and 'partialExecutionSummaries' keys); "
        f"got keys {sorted(body)}"
    )

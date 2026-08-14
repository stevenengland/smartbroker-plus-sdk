"""The credentials every resource test stubs its transport with, and the headers they produce.

Each resource test builds an ``ApiKeyBearerPolicy`` over a mocked httpx client
and then verifies the headers that policy put on the request. The two halves
have to agree, so they are stated once here instead of once per test file: a
copy that drifts from the policy it is checked against turns a real header
regression into a passing test.
"""

API_KEY = "key"  # pragma: allowlist secret
BEARER = "tok"  # pragma: allowlist secret


def default_headers() -> dict[str, str]:
    """The headers the stubbed auth policies put on every request."""
    return {"Authorization": f"Bearer {BEARER}", "X-API-KEY": API_KEY}

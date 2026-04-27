import os

import pytest


def test_sandbox_url_contains_sand_domain() -> None:
    url = os.environ.get("SB_SANDBOX_BASE_URL", "")
    if not url:
        pytest.skip("SB_SANDBOX_BASE_URL not set")
    assert ".sand." in url, f"sandbox URL must contain .sand.: {url!r}"

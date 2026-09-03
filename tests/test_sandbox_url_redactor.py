"""Unit tests for the sandbox URL redactor.

Covers spec-file loading (multi-parameter path templates, missing /
unparseable spec failure mode) and the pure recursive URL-substring
rewriter over sample payloads.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.sandbox._response_redactor import (  # private-import-allow: test-suite-internal helper
    JsonValue,
)
from tests.sandbox._url_redactor import (  # private-import-allow: test-suite-internal helper
    load_url_templates,
    redact_urls,
)

_SPEC_MULTI_PARAM = (
    "openapi: 3.0.0\n"
    "paths:\n"
    "  /v1/portfolios/{portfolioId}/orders/{orderId}/modify:\n"
    "    post:\n"
    "      summary: modify an order\n"
)

_SPEC_SINGLE_PARAM = (
    "openapi: 3.0.0\n"
    "paths:\n"
    "  /v1/portfolios/{portfolioId}/orders/calculate/basic:\n"
    "    post:\n"
    "      summary: calculate basic order\n"
)


def _write_spec(tmp_path: Path, name: str, body: str) -> Path:
    spec_path = tmp_path / name
    spec_path.write_text(body, encoding="utf-8")
    return spec_path


class TestLoadUrlTemplates:
    def test_load_url_templates_raises_with_missing_file_named(
        self, tmp_path: Path
    ) -> None:
        missing = tmp_path / "nope.yaml"

        with pytest.raises(FileNotFoundError) as excinfo:
            load_url_templates([missing])

        assert str(missing) in str(excinfo.value)

    def test_load_url_templates_raises_with_unparseable_file_named(
        self, tmp_path: Path
    ) -> None:
        bad = _write_spec(tmp_path, "bad.yaml", "paths:\n  /x: [: not yaml")

        with pytest.raises(ValueError) as excinfo:
            load_url_templates([bad])

        assert str(bad) in str(excinfo.value)


class TestRedactUrls:
    def test_redact_urls_rewrites_every_segment_in_multi_param_template(
        self, tmp_path: Path
    ) -> None:
        spec = _write_spec(tmp_path, "multi.yaml", _SPEC_MULTI_PARAM)
        templates = load_url_templates([spec])
        payload: dict[str, JsonValue] = {
            "instance": "/b2b/api/v1/portfolios/8912345678/orders/77654321/modify",
        }

        result = redact_urls(payload, templates)

        assert result == {
            "instance": "/b2b/api/v1/portfolios/<PORTFOLIO_ID>/orders/<ORDER_ID>/modify",
        }

    def test_redact_urls_recurses_and_does_not_mutate_input(
        self, tmp_path: Path
    ) -> None:
        spec = _write_spec(tmp_path, "single.yaml", _SPEC_SINGLE_PARAM)
        templates = load_url_templates([spec])
        original_url = "/b2b/api/v1/portfolios/8912345678/orders/calculate/basic"
        inner_first: dict[str, JsonValue] = {"instance": original_url, "code": 400}
        inner_deep: dict[str, JsonValue] = {"instance": original_url, "label": "keep"}
        payload: dict[str, JsonValue] = {
            "errors": [inner_first, {"nested": inner_deep}],
            "meta": {"untouched": "no path here"},
        }

        result = redact_urls(payload, templates)

        redacted_url = "/b2b/api/v1/portfolios/<PORTFOLIO_ID>/orders/calculate/basic"
        assert result == {
            "errors": [
                {"instance": redacted_url, "code": 400},
                {"nested": {"instance": redacted_url, "label": "keep"}},
            ],
            "meta": {"untouched": "no path here"},
        }
        assert inner_first["instance"] == original_url
        assert inner_deep["instance"] == original_url

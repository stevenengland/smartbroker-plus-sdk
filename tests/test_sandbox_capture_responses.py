"""Unit tests for the sandbox capture-script guard rails and corpus writer.

Covers the `.sand.` URL safety guard, the SB_SANDBOX_* env-var contract
via an injected env mapping (mirroring bootstrap_token), the endpoint
classifier, and the redacted-corpus writer against fake raw capture
files.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.sandbox import capture_responses


class TestSandGuard:
    def test_aborts_when_base_url_lacks_sand(self) -> None:
        env = {
            "SB_SANDBOX_BASE_URL": "https://api.example.com",
            "SB_SANDBOX_CLIENT_ID": "cid",
            "SB_SANDBOX_CLIENT_SECRET": "secret",
            "SB_SANDBOX_MUTATING_PORTFOLIO_ID": "8904485001",
        }
        with pytest.raises(SystemExit) as exc:
            capture_responses._run_from_env(env=env)
        assert "api.example.com" in str(exc.value)

    def test_missing_env_var_aborts_with_clear_message(self) -> None:
        env = {"SB_SANDBOX_BASE_URL": "https://api.sand.example.com"}
        with pytest.raises(SystemExit) as exc:
            capture_responses._run_from_env(env=env)
        assert "SB_SANDBOX_CLIENT_ID" in str(exc.value)


def test_classify_endpoint_maps_order_flow_filenames() -> None:
    classify = capture_responses._classify_endpoint
    assert (
        classify("POST_b2b_api_v1_portfolios_8904485001_orders_calculate_basic.json")
        == "POST_calculate"
    )
    assert (
        classify("POST_b2b_api_v1_portfolios_8904485001_orders_create_basic.json")
        == "POST_place"
    )
    assert (
        classify(
            "GET_b2b_api_v1_portfolios_8904485001_orders_777_modification-properties.json"
        )
        == "GET_modification-properties"
    )
    assert classify("GET_b2b_api_v1_portfolios_8904485001.json") is None


def test_write_redacted_corpus_lays_out_and_redacts(tmp_path: Path) -> None:
    # given — a raw capture dir for one model
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    (
        raw_dir / "POST_b2b_api_v1_portfolios_8904485001_orders_calculate_basic.json"
    ).write_text(
        json.dumps({"portfolioId": "8904485001", "calculatedOrder": {"units": 1.0}})
    )
    (raw_dir / "GET_b2b_api_v1_portfolios_8904485001.json").write_text(
        json.dumps({"skip": "me"})
    )
    corpus_root = tmp_path / "corpus"
    config = {"portfolioId": "<PORTFOLIO_ID>"}
    # when
    written = capture_responses.write_redacted_corpus(
        raw_dir, "market", corpus_root, config
    )
    # then
    target = corpus_root / "market" / "POST_calculate.json"
    assert written == [target]
    payload = json.loads(target.read_text())
    assert payload["portfolioId"] == "<PORTFOLIO_ID>"
    assert payload["calculatedOrder"] == {"units": 1.0}
    assert not (
        corpus_root / "market" / "GET_b2b_api_v1_portfolios_8904485001.json"
    ).exists()

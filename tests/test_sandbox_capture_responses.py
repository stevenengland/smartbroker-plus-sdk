"""Unit tests for the sandbox capture-script guard rails and corpus writer.

Covers the `.sand.` URL safety guard, the SB_SANDBOX_* env-var contract
via an injected env mapping (mirroring bootstrap_token), the endpoint
classifier, and the redacted-corpus writer against fake raw capture
files.
"""

from __future__ import annotations

import json
import logging
import os
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Optional, cast

import pytest
from mockito import mock, unstub, verify, when

from smartbroker_plus_sdk import SmartbrokerClient
from tests.sandbox import capture_responses
from tests.sandbox._url_redactor import (  # private-import-allow: test-suite-internal helper
    load_url_templates,
    redact_urls,
)
from tests.sandbox.mutating._assets import (  # private-import-allow: test-suite-internal helper
    MERCEDES_BENZ_GETTEX,
)
from tests.sandbox.mutating._cleanup_registry import (  # private-import-allow: test-suite-internal helper
    CleanupRegistry,
)
from tests.sandbox.mutating._descriptors import (  # private-import-allow: test-suite-internal helper
    MarketDescriptor,
    QuoteDescriptor,
)


class TestSandGuard:
    def test_aborts_when_base_url_lacks_sand(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        env = {
            "SB_SANDBOX_BASE_URL": "https://api.example.com",
            "SB_SANDBOX_CLIENT_ID": "cid",
            "SB_SANDBOX_CLIENT_SECRET": "secret",
            "SB_SANDBOX_MUTATING_PORTFOLIO_ID": "8904485001",
        }
        with pytest.raises(SystemExit) as exc:
            capture_responses._run_from_env(env=env)
        assert exc.value.code == 2
        assert "api.example.com" in capsys.readouterr().err

    def test_missing_env_var_aborts_with_clear_message(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        env = {"SB_SANDBOX_BASE_URL": "https://api.sand.example.com"}
        with pytest.raises(SystemExit) as exc:
            capture_responses._run_from_env(env=env)
        assert exc.value.code == 2
        assert "SB_SANDBOX_CLIENT_ID" in capsys.readouterr().err


def test_classify_endpoint_maps_order_flow_filenames() -> None:
    classify = capture_responses._classify_endpoint
    assert (
        classify("POST_b2b_api_v1_portfolios_8904485001_orders_calculate_basic.json")
        == "POST_calculate"
    )
    assert (
        classify("POST_b2b_api_v1_portfolios_8904485001_orders_calculate_realtime.json")
        == "POST_calculate"
    )
    assert (
        classify("POST_b2b_api_v1_portfolios_8904485001_orders_create_basic.json")
        == "POST_place"
    )
    assert (
        classify("POST_b2b_api_v1_portfolios_8904485001_orders_create_realtime.json")
        == "POST_place"
    )
    assert (
        classify(
            "GET_b2b_api_v1_portfolios_8904485001_orders_777_modification-properties.json"
        )
        == "GET_modification-properties"
    )
    assert (
        classify(
            "POST_b2b_api_v1_portfolios_8904485001_orders_777_calculate-modification.json"
        )
        == "POST_calculate_modification"
    )
    assert (
        classify("POST_b2b_api_v1_portfolios_8904485001_orders_777_modify.json")
        == "POST_modify"
    )
    assert (
        classify(
            "GET_b2b_api_v1_portfolios_8904485001_orders_777_modification-history.json"
        )
        == "GET_modification-history"
    )
    assert classify("GET_b2b_api_v1_portfolios_8904485001.json") is None


class TestDriveModelDispatch:
    def teardown_method(self) -> None:
        unstub()

    def _stub_client_with_orders(self) -> SimpleNamespace:
        orders = mock()
        return SimpleNamespace(
            orders=orders,
            order_modifications=mock(),
        )

    def _settled_order(self) -> SimpleNamespace:
        """An ``orders.get`` result whose single item is already terminal."""
        return SimpleNamespace(items=[SimpleNamespace(status="EXECUTED")])

    def test_basic_descriptor_uses_calculate_and_place(self) -> None:
        client = self._stub_client_with_orders()
        descriptor = MarketDescriptor(
            name="market_buy_equity",
            direction="BUY",
            units=1.0,
            asset=MERCEDES_BENZ_GETTEX,
        )
        calculated = mock()
        order = SimpleNamespace(id="o-1", number="n-1")
        when(client.orders).calculate(...).thenReturn(calculated)
        when(client.orders).place(...).thenReturn(order)
        when(client.orders).get(...).thenReturn(self._settled_order())
        registry = CleanupRegistry(portfolio_id="P-MUT")

        capture_responses._drive_model(
            cast(SmartbrokerClient, client),
            "P-MUT",
            descriptor,
            "market",
            registry,
            capture_responses.CaptureSession(),
        )

        verify(client.orders, times=1).calculate(...)
        verify(client.orders, times=1).place(...)
        verify(client.orders, times=0).calculate_realtime(...)
        verify(client.orders, times=0).place_realtime(...)

    def test_realtime_descriptor_uses_calculate_realtime_and_place_realtime(
        self,
    ) -> None:
        client = self._stub_client_with_orders()
        descriptor = QuoteDescriptor(
            name="quote_basic",
            direction="BUY",
            units=1.0,
            asset=MERCEDES_BENZ_GETTEX,
        )
        calculated = mock()
        order = SimpleNamespace(id="o-2", number="n-2")
        when(client.orders).calculate_realtime(...).thenReturn(calculated)
        when(client.orders).place_realtime(...).thenReturn(order)
        when(client.orders).get(...).thenReturn(self._settled_order())
        registry = CleanupRegistry(portfolio_id="P-MUT")

        capture_responses._drive_model(
            cast(SmartbrokerClient, client),
            "P-MUT",
            descriptor,
            "quote",
            registry,
            capture_responses.CaptureSession(),
        )

        verify(client.orders, times=1).calculate_realtime(...)
        verify(client.orders, times=1).place_realtime(...)
        verify(client.orders, times=0).calculate(...)
        verify(client.orders, times=0).place(...)


def test_write_redacted_corpus_lays_out_and_redacts(tmp_path: Path) -> None:
    # given — a raw capture dir for one model
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    (
        raw_dir / "POST_b2b_api_v1_portfolios_8904485001_orders_calculate_basic.json"
    ).write_text(
        json.dumps({"portfolioId": "8904485001", "calculatedOrder": {"units": 1.0}}),
        encoding="utf-8",
    )
    (raw_dir / "GET_b2b_api_v1_portfolios_8904485001.json").write_text(
        json.dumps({"skip": "me"}), encoding="utf-8"
    )
    corpus_root = tmp_path / "corpus"
    config = {"portfolioId": "<PORTFOLIO_ID>"}
    # when
    written = capture_responses.write_redacted_corpus(
        raw_dir, "market", "buy", corpus_root, config, []
    )
    # then
    target = corpus_root / "market" / "buy" / "POST_calculate.json"
    assert written == [target]
    payload = json.loads(target.read_text(encoding="utf-8"))
    assert payload["portfolioId"] == "<PORTFOLIO_ID>"
    assert payload["calculatedOrder"] == {"units": 1.0}
    assert not (
        corpus_root / "market" / "buy" / "GET_b2b_api_v1_portfolios_8904485001.json"
    ).exists()


def test_write_redacted_corpus_chains_url_redaction_after_field_redaction(
    tmp_path: Path,
) -> None:
    # given — a payload carrying both a body-field leak and a URL-string leak
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    real_id = "8912345678"
    leaky_instance = f"/b2b/api/v1/portfolios/{real_id}/orders/calculate/basic"
    (
        raw_dir / "POST_b2b_api_v1_portfolios_8912345678_orders_calculate_basic.json"
    ).write_text(
        json.dumps({"depotNumber": real_id, "instance": leaky_instance}),
        encoding="utf-8",
    )
    spec_file = tmp_path / "spec.yaml"
    spec_file.write_text(
        "openapi: 3.0.0\n"
        "paths:\n"
        "  /v1/portfolios/{portfolioId}/orders/calculate/basic:\n"
        "    post:\n"
        "      summary: calculate basic order\n",
        encoding="utf-8",
    )
    templates = load_url_templates([spec_file])
    corpus_root = tmp_path / "corpus"
    config = {"depotNumber": "<PORTFOLIO_ID>"}

    # when
    written = capture_responses.write_redacted_corpus(
        raw_dir,
        "market",
        "buy",
        corpus_root,
        config,
        templates,
    )

    # then — both leaks replaced, surrounding URL path intact
    target = corpus_root / "market" / "buy" / "POST_calculate.json"
    assert written == [target]
    payload = json.loads(target.read_text(encoding="utf-8"))
    redacted_instance = "/b2b/api/v1/portfolios/<PORTFOLIO_ID>/orders/calculate/basic"
    assert payload == {
        "depotNumber": "<PORTFOLIO_ID>",
        "instance": redacted_instance,
    }
    assert real_id not in target.read_text(encoding="utf-8")


def test_is_v2_list_file_matches_only_the_scoped_v2_get() -> None:
    is_v2 = capture_responses._is_v2_list_file
    assert is_v2("GET_b2b_api_v2_portfolios_8904485001_orders_open.json", "open")
    # wrong scope
    assert not is_v2(
        "GET_b2b_api_v2_portfolios_8904485001_orders_open.json", "executed"
    )
    # v1 path is not the V2 list
    assert not is_v2("GET_b2b_api_v1_portfolios_8904485001_orders_open.json", "open")
    # token/auth calls and other methods are skipped
    assert not is_v2(
        "POST_realms_smartbroker_protocol_openid_connect_token.json", "open"
    )


def test_write_readonly_v2_list_corpus_lays_out_and_redacts(tmp_path: Path) -> None:
    # given — a raw capture dir holding the V2 list GET plus a token call
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    (raw_dir / "GET_b2b_api_v2_portfolios_8904485001_orders_open.json").write_text(
        json.dumps(
            {
                "items": [{"portfolioId": "8904485001", "number": "7921853"}],
                "partialExecutionSummaries": {},
                "size": 1,
                "total": 1,
            }
        ),
        encoding="utf-8",
    )
    (raw_dir / "POST_realms_smartbroker_token.json").write_text(
        json.dumps({"access_token": "skip-me"}), encoding="utf-8"
    )
    corpus_root = tmp_path / "corpus"
    config = {"portfolioId": "<PORTFOLIO_ID>"}

    # when
    written = capture_responses.write_readonly_v2_list_corpus(
        raw_dir, "open", corpus_root, config, []
    )

    # then — laid out under orders_v2/<scope>/, identifier redacted
    target = corpus_root / "orders_v2" / "open" / "GET_orders_open.json"
    assert written == target
    payload = json.loads(target.read_text(encoding="utf-8"))
    assert payload["items"][0]["portfolioId"] == "<PORTFOLIO_ID>"
    assert payload["partialExecutionSummaries"] == {}
    # the token call is never written into the corpus
    assert (
        not (corpus_root / "orders_v2" / "open")
        .joinpath("POST_realms_smartbroker_token.json")
        .exists()
    )


def test_write_readonly_v2_list_corpus_returns_none_without_a_match(
    tmp_path: Path,
) -> None:
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    (raw_dir / "POST_realms_smartbroker_token.json").write_text(
        json.dumps({"access_token": "skip-me"}), encoding="utf-8"
    )
    written = capture_responses.write_readonly_v2_list_corpus(
        raw_dir, "open", tmp_path / "corpus", {}, []
    )
    assert written is None


def test_is_tradeability_file_matches_only_the_v2_tradeability_get() -> None:
    is_trade = capture_responses._is_tradeability_file
    assert is_trade(
        "GET_b2b_api_v2_portfolios_8904485001_tradeability_DE000GQ749P5.json"
    )
    # the V2 order list is not a tradeability response
    assert not is_trade("GET_b2b_api_v2_portfolios_8904485001_orders_open.json")
    # token/auth calls and other methods are skipped
    assert not is_trade("POST_realms_smartbroker_protocol_openid_connect_token.json")


def test_write_readonly_tradeability_turbo_corpus_lays_out_and_redacts(
    tmp_path: Path,
) -> None:
    # given — a raw capture dir holding the tradeability GET plus a token call
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    (
        raw_dir / "GET_b2b_api_v2_portfolios_8904485001_tradeability_DE000GQ749P5.json"
    ).write_text(
        json.dumps(
            {
                "tradeable": True,
                "buy": {
                    "authorized": False,
                    "tradeable": True,
                    "assetDetails": {
                        "name": "Goldman Sachs Bank Europe SE",
                        "isin": "DE000GQ749P5",
                        "portfolioId": "8904485001",
                        "isTurboCertificate": True,
                    },
                    "authorizedReasons": ["FTG_NOT_ACCEPTED"],
                },
            }
        ),
        encoding="utf-8",
    )
    (raw_dir / "POST_realms_smartbroker_token.json").write_text(
        json.dumps({"access_token": "skip-me"}), encoding="utf-8"
    )
    corpus_root = tmp_path / "corpus"
    config = {"portfolioId": "<PORTFOLIO_ID>"}

    # when
    written = capture_responses.write_readonly_tradeability_turbo_corpus(
        raw_dir, corpus_root, config, []
    )

    # then — laid out under tradeability/turbo/, identifier redacted
    target = corpus_root / "tradeability" / "turbo" / "GET_tradeability_check.json"
    assert written == target
    payload = json.loads(target.read_text(encoding="utf-8"))
    assert payload["buy"]["assetDetails"]["portfolioId"] == "<PORTFOLIO_ID>"
    assert payload["buy"]["assetDetails"]["isTurboCertificate"] is True
    # the token call is never written into the corpus
    assert (
        not (corpus_root / "tradeability" / "turbo")
        .joinpath("POST_realms_smartbroker_token.json")
        .exists()
    )


def test_write_readonly_tradeability_turbo_corpus_returns_none_without_a_match(
    tmp_path: Path,
) -> None:
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    (raw_dir / "POST_realms_smartbroker_token.json").write_text(
        json.dumps({"access_token": "skip-me"}), encoding="utf-8"
    )
    written = capture_responses.write_readonly_tradeability_turbo_corpus(
        raw_dir, tmp_path / "corpus", {}, []
    )
    assert written is None


def test_write_error_corpus_routes_by_message_key_and_redacts(
    tmp_path: Path,
) -> None:
    # given — a raw calculate response holding an RFC 9457 error body whose
    # properties.messageKey is the target key, alongside an auth call
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    (
        raw_dir / "POST_b2b_api_v1_portfolios_8904485001_orders_calculate_basic.json"
    ).write_text(
        json.dumps(
            {
                "type": "about:blank",
                "title": "Mindest-Anlagebetrag größer als Buyingpower",
                "status": 400,
                "detail": "Der Mindest-Anlagebetrag übersteigt die derzeitige Buyingpower.",
                "instance": "/v1/portfolios/8904485001/orders/calculate/basic",
                "properties": {"messageKey": "MININVAMOUNT_EXCEEDS_BP"},
            }
        ),
        encoding="utf-8",
    )
    (raw_dir / "POST_realms_smartbroker_token.json").write_text(
        json.dumps({"access_token": "skip-me"}), encoding="utf-8"
    )
    corpus_root = tmp_path / "corpus"
    spec_file = tmp_path / "spec.yaml"
    spec_file.write_text(
        "paths:\n"
        "  /v1/portfolios/{portfolioId}/orders/calculate/basic:\n"
        "    post: {}\n",
        encoding="utf-8",
    )
    url_templates = list(load_url_templates([spec_file]))

    # when
    written = capture_responses.write_error_corpus(
        raw_dir, "MININVAMOUNT_EXCEEDS_BP", corpus_root, {}, url_templates
    )

    # then — laid out under errors/<messageKey>.json, instance URL redacted
    target = corpus_root / "errors" / "MININVAMOUNT_EXCEEDS_BP.json"
    assert written == target
    payload = json.loads(target.read_text(encoding="utf-8"))
    assert payload["properties"]["messageKey"] == "MININVAMOUNT_EXCEEDS_BP"
    assert "8904485001" not in payload["instance"]
    # the token call is never written into the corpus
    assert not (corpus_root / "errors" / "POST_realms_smartbroker_token.json").exists()


def test_write_error_corpus_returns_none_without_a_matching_error_body(
    tmp_path: Path,
) -> None:
    # given — only a successful calculate (orderData) and an auth call; no
    # body carries the target messageKey
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    (
        raw_dir / "POST_b2b_api_v1_portfolios_8904485001_orders_calculate_basic.json"
    ).write_text(json.dumps({"orderData": {"isin": "US67066G1040"}}), encoding="utf-8")
    (raw_dir / "POST_realms_smartbroker_token.json").write_text(
        json.dumps({"access_token": "skip-me"}), encoding="utf-8"
    )

    written = capture_responses.write_error_corpus(
        raw_dir, "MININVAMOUNT_EXCEEDS_BP", tmp_path / "corpus", {}, []
    )
    assert written is None


class TestLoadUrlSpecFiles:
    def _write_config(self, tmp_path: Path, body: str) -> Path:
        config_path = tmp_path / "_redaction.toml"
        config_path.write_text(body, encoding="utf-8")
        return config_path

    def test_resolves_repo_relative_entries_against_repo_root(
        self, tmp_path: Path
    ) -> None:
        config_path = self._write_config(
            tmp_path,
            "[url_redaction]\n"
            'required_spec_files = ["docs/api/foo.yaml", "docs/api/bar.yaml"]\n',
        )
        repo_root = tmp_path / "repo"
        (repo_root / "docs/api").mkdir(parents=True)
        (repo_root / "docs/api/foo.yaml").write_text("paths: {}\n", encoding="utf-8")
        (repo_root / "docs/api/bar.yaml").write_text("paths: {}\n", encoding="utf-8")

        resolved = capture_responses._load_url_spec_files(config_path, repo_root)

        assert resolved == [
            repo_root / "docs/api/foo.yaml",
            repo_root / "docs/api/bar.yaml",
        ]

    def test_raises_when_url_redaction_table_missing(self, tmp_path: Path) -> None:
        config_path = self._write_config(tmp_path, '[placeholders]\nfoo = "bar"\n')

        with pytest.raises(ValueError) as excinfo:
            capture_responses._load_url_spec_files(config_path, tmp_path)

        assert "url_redaction" in str(excinfo.value)
        assert str(config_path) in str(excinfo.value)

    def test_raises_when_required_spec_files_key_missing(self, tmp_path: Path) -> None:
        config_path = self._write_config(tmp_path, "[url_redaction]\n")

        with pytest.raises(ValueError) as excinfo:
            capture_responses._load_url_spec_files(config_path, tmp_path)

        assert "required_spec_files" in str(excinfo.value)
        assert str(config_path) in str(excinfo.value)

    def test_raises_when_required_spec_files_not_a_list(self, tmp_path: Path) -> None:
        config_path = self._write_config(
            tmp_path,
            '[url_redaction]\nrequired_spec_files = "docs/api/foo.yaml"\n',
        )

        with pytest.raises(ValueError) as excinfo:
            capture_responses._load_url_spec_files(config_path, tmp_path)

        assert "required_spec_files" in str(excinfo.value)

    def test_skips_an_absent_optional_spec_and_keeps_the_present_ones(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        config_path = self._write_config(
            tmp_path,
            "[url_redaction]\n"
            'required_spec_files = ["docs/api/b2b.yaml"]\n'
            'optional_spec_files = ["docs/api/token.yaml"]\n',
        )
        repo_root = tmp_path / "repo"
        (repo_root / "docs/api").mkdir(parents=True)
        (repo_root / "docs/api/b2b.yaml").write_text("paths: {}\n", encoding="utf-8")

        with caplog.at_level(logging.WARNING, logger="sandbox.capture"):
            resolved = capture_responses._load_url_spec_files(config_path, repo_root)

        assert resolved == [repo_root / "docs/api/b2b.yaml"]
        assert [record.levelname for record in caplog.records] == ["WARNING"]

    def test_warns_naming_the_absent_optional_spec(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        spec_entry = "docs/api_official/_vendor/swagger/retiring-api.yaml"
        config_path = self._write_config(
            tmp_path,
            "[url_redaction]\n"
            "required_spec_files = []\n"
            f'optional_spec_files = ["{spec_entry}"]\n',
        )

        with caplog.at_level(logging.WARNING, logger="sandbox.capture"):
            capture_responses._load_url_spec_files(config_path, tmp_path)

        assert str(tmp_path / spec_entry) in caplog.text

    def test_raises_actionable_error_when_a_required_spec_file_is_absent(
        self, tmp_path: Path
    ) -> None:
        spec_entry = "docs/api_official/_vendor/swagger/b2b-api-docs.yaml"
        config_path = self._write_config(
            tmp_path,
            f'[url_redaction]\nrequired_spec_files = ["{spec_entry}"]\n',
        )

        with pytest.raises(FileNotFoundError) as excinfo:
            capture_responses._load_url_spec_files(config_path, tmp_path)

        message = str(excinfo.value)
        assert str(tmp_path / spec_entry) in message
        assert "SB_VENDOR_DOCS_REMOTE" in message
        assert "tools/hydrate_vendor_docs.sh" in message

    def test_shipped_config_needs_only_the_b2b_spec(self, tmp_path: Path) -> None:
        """The retired token and transaction services contribute no spec."""
        b2b_spec = tmp_path / "docs/api_official/_vendor/swagger/b2b-api-docs.yaml"
        b2b_spec.parent.mkdir(parents=True)
        b2b_spec.write_text("paths: {}\n", encoding="utf-8")
        shipped_config = Path(capture_responses.__file__).parent / "_redaction.toml"

        resolved = capture_responses._load_url_spec_files(shipped_config, tmp_path)

        assert resolved == [b2b_spec]


class TestCorpusWritingContext:
    """The seam every capture descriptor resolves its redaction inputs through."""

    def test_compiles_templates_from_every_spec_that_is_present(
        self, tmp_path: Path
    ) -> None:
        config_path = tmp_path / "_redaction.toml"
        config_path.write_text(
            '[placeholders]\naccountNumber = "[ACCOUNT_NUMBER]"\n'
            "\n[url_redaction]\n"
            'required_spec_files = ["docs/api/b2b.yaml"]\n'
            'optional_spec_files = ["docs/api/token.yaml"]\n',
            encoding="utf-8",
        )
        repo_root = tmp_path / "repo"
        (repo_root / "docs/api").mkdir(parents=True)
        (repo_root / "docs/api/b2b.yaml").write_text(
            "paths:\n  /b2b/api/v1/portfolios/{portfolioId}:\n    get: {}\n",
            encoding="utf-8",
        )
        (repo_root / "docs/api/token.yaml").write_text(
            "paths:\n  /token/api/v1/profiles/{profileId}:\n    get: {}\n",
            encoding="utf-8",
        )

        _, _, url_templates = capture_responses._corpus_writing_context(
            config_path, repo_root
        )

        assert redact_urls(
            ["/b2b/api/v1/portfolios/1234", "/token/api/v1/profiles/5678"],
            url_templates,
        ) == [
            "/b2b/api/v1/portfolios/<PORTFOLIO_ID>",
            "/token/api/v1/profiles/<PROFILE_ID>",
        ]

    def test_absent_hydration_target_surfaces_the_actionable_error(
        self, tmp_path: Path
    ) -> None:
        spec_entry = "docs/api_official/_vendor/swagger/b2b-api-docs.yaml"
        config_path = tmp_path / "_redaction.toml"
        config_path.write_text(
            '[placeholders]\naccountNumber = "[ACCOUNT_NUMBER]"\n'
            f'\n[url_redaction]\nrequired_spec_files = ["{spec_entry}"]\n',
            encoding="utf-8",
        )
        repo_root = tmp_path / "repo"
        repo_root.mkdir()

        with pytest.raises(FileNotFoundError) as excinfo:
            capture_responses._corpus_writing_context(config_path, repo_root)

        message = str(excinfo.value)
        assert str(repo_root / spec_entry) in message
        assert "SB_VENDOR_DOCS_REMOTE" in message
        assert "tools/hydrate_vendor_docs.sh" in message


class TestCaptureSession:
    def test_spot_cache_defaults_to_empty_dict(self) -> None:
        session = capture_responses.CaptureSession()
        assert session.spot_cache == {}

    def test_clear_drops_cached_state(self) -> None:
        from decimal import Decimal

        session = capture_responses.CaptureSession()
        session.spot_cache[("US67066G1040", "NAD")] = Decimal("100")
        session.clear()
        assert session.spot_cache == {}

    def test_clear_keeps_recorded_failures(self) -> None:
        """Teardown drops the spot cache but preserves ``failures``.

        The entry point reads ``session.failures`` after teardown to
        compute the exit code, so ``clear()`` must not wipe it.
        """
        session = capture_responses.CaptureSession()
        session.failures.append(
            capture_responses.DescriptorFailure(
                descriptor="quote_buy_equity",
                stage="place",
                message_key=None,
                detail="boom",
            ),
        )
        session.clear()
        assert len(session.failures) == 1

    def test_each_session_holds_independent_cache(self) -> None:
        first = capture_responses.CaptureSession()
        second = capture_responses.CaptureSession()
        first.spot_cache[("US67066G1040", "NAD")] = Decimal("100")
        assert second.spot_cache == {}


class TestSpotResolverCaptureSuppression:
    """The spot resolver must not let its QUOTE calc reach the corpus."""

    def teardown_method(self) -> None:
        unstub()
        os.environ.pop("SB_SANDBOX_CAPTURE_DIR", None)

    def test_resolver_unsets_capture_dir_during_resolution_then_restores(self) -> None:
        client = SimpleNamespace(orders=mock())
        session = capture_responses.CaptureSession()
        observed: list[Optional[str]] = []

        def _fake_resolve(*_args: object, **_kwargs: object) -> Decimal:
            observed.append(os.environ.get("SB_SANDBOX_CAPTURE_DIR"))
            return Decimal("100")

        when(capture_responses).resolve_spot(...).thenAnswer(_fake_resolve)
        resolver = capture_responses._make_spot_resolver(
            cast(SmartbrokerClient, client),
            "P-MUT",
            session,
        )
        os.environ["SB_SANDBOX_CAPTURE_DIR"] = "/tmp/capture"

        spot = resolver("DE0007100000", "GETTEX", Decimal("1"))

        assert spot == Decimal("100")
        assert observed == [None]
        assert os.environ["SB_SANDBOX_CAPTURE_DIR"] == "/tmp/capture"


class TestTeardownCaptureRun:
    """Run-final teardown chains the full cleanup registry contract.

    Bracket-driven SELL descriptors call
    ``registry.register_open_position`` before placing the resting SELL
    (see ``tests/sandbox/mutating/_bracketing.py``). A partial-bracket
    failure leaves inventory on the depot, so the capture script's
    teardown must mirror the conftest fixture and chain
    ``cancel_all`` → ``flatten_positions`` → ``assert_drained``.
    Otherwise a silent leak accumulates against the finite sandbox
    budget across re-runs.
    """

    def teardown_method(self) -> None:
        unstub()

    def test_chains_cancel_flatten_and_drain_in_order(self) -> None:
        session = capture_responses.CaptureSession()
        registry = mock(CleanupRegistry)
        client = mock(SmartbrokerClient)
        httpx_client = mock()
        order: list[str] = []
        when(registry).cancel_all(...).thenAnswer(
            lambda *_a, **_kw: order.append("cancel_all"),
        )
        when(registry).flatten_positions(...).thenAnswer(
            lambda *_a, **_kw: order.append("flatten_positions"),
        )
        when(registry).assert_drained(...).thenAnswer(
            lambda *_a, **_kw: order.append("assert_drained"),
        )
        when(httpx_client).close().thenReturn(None)

        capture_responses._teardown_capture_run(
            session,
            cast(CleanupRegistry, registry),
            cast(SmartbrokerClient, client),
            httpx_client,
        )

        assert order == ["cancel_all", "flatten_positions", "assert_drained"]
        verify(httpx_client).close()

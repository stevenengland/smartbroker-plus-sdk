"""Tests for the cost report CLI command."""

from typing import Any

import smartbroker_plus_sdk._cli._cost_report_cmd as cost_report_cmd_mod
from mockito import when
from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk._models._cost_report import CostReport


def _make_report_with_n_positions(n: int) -> CostReport:
    return CostReport.model_validate(
        {
            "orderData": {"isin": "DE0001234567"},
            "costsData": [
                {"amount": f"{i}.00", "percentage": "1.0"} for i in range(1, n + 1)
            ],
        }
    )


class _FakeCostReportResource:
    def __init__(self, report: CostReport) -> None:
        self._report = report

    def get_cost_estimation(
        self, portfolio_id: str, exante_request_id: str
    ) -> CostReport:
        return self._report


class _FakeClient:
    def __init__(self, report: CostReport) -> None:
        self.cost_report = _FakeCostReportResource(report)


def test_cost_report_help(runner: Any) -> None:
    result = runner.invoke(app, ["cost-report", "--help"])
    assert result.exit_code == 0
    assert "estimate" in result.output


def test_cost_report_estimate_subcommand_exists(runner: Any) -> None:
    result = runner.invoke(app, ["cost-report", "estimate", "--help"])
    assert result.exit_code == 0
    assert "--portfolio" in result.output
    assert "--exante-request-id" in result.output


class _PortfolioCapturingCostReportResource:
    def __init__(self, report: CostReport) -> None:
        self._report = report
        self.portfolio_id: str | None = None

    def get_cost_estimation(
        self, portfolio_id: str, exante_request_id: str
    ) -> CostReport:
        self.portfolio_id = portfolio_id
        return self._report


class _PortfolioCapturingClient:
    def __init__(self, report: CostReport) -> None:
        self.cost_report = _PortfolioCapturingCostReportResource(report)


class TestCostReportPortfolioEnvSupport:
    def test_env_supplies_portfolio_when_flag_absent(
        self, runner: Any, monkeypatch: Any
    ) -> None:
        monkeypatch.setenv("SMARTBROKER_PORTFOLIO", "P-ENV")
        client = _PortfolioCapturingClient(_make_report_with_n_positions(1))
        when(cost_report_cmd_mod).make_client(...).thenReturn(client)

        result = runner.invoke(
            app,
            ["cost-report", "estimate", "--exante-request-id", "E1"],
        )

        assert result.exit_code == 0, result.output + result.stderr
        assert client.cost_report.portfolio_id == "P-ENV"

    def test_explicit_flag_overrides_env(self, runner: Any, monkeypatch: Any) -> None:
        monkeypatch.setenv("SMARTBROKER_PORTFOLIO", "P-ENV")
        client = _PortfolioCapturingClient(_make_report_with_n_positions(1))
        when(cost_report_cmd_mod).make_client(...).thenReturn(client)

        result = runner.invoke(
            app,
            [
                "cost-report",
                "estimate",
                "--portfolio",
                "P-FLAG",
                "--exante-request-id",
                "E1",
            ],
        )

        assert result.exit_code == 0, result.output + result.stderr
        assert client.cost_report.portfolio_id == "P-FLAG"

    def test_help_advertises_portfolio_env_var(self, runner: Any) -> None:
        result = runner.invoke(app, ["cost-report", "estimate", "--help"])

        assert result.exit_code == 0
        assert "SMARTBROKER_PORTFOLIO" in result.output


class TestCostReportDetailFormat:
    def test_detail_renders_report_once_with_multiple_positions(
        self,
        runner: Any,
    ) -> None:
        report = _make_report_with_n_positions(3)
        when(cost_report_cmd_mod).make_client(...).thenReturn(_FakeClient(report))

        result = runner.invoke(
            app,
            [
                "--output",
                "detail",
                "cost-report",
                "estimate",
                "--portfolio",
                "P1",
                "--exante-request-id",
                "E1",
            ],
        )

        assert result.exit_code == 0
        assert result.output.count("Order Data") == 1
        assert result.output.count("Costs") == 1

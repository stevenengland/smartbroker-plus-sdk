"""Tests for the cost report CLI command."""

from tests._fake_broker import (
    B2B,
    FakeBroker,
)
from tests.cli._harness import (
    Sbplus,
)

_COST_REPORT = f"{B2B}/portfolios/{{portfolio}}/orders/costreport/{{exante}}"


def _report_with_n_positions(n: int) -> dict[str, object]:
    return {
        "orderData": {"isin": "DE0001234567"},
        "costsData": [
            {"amount": f"{i}.00", "percentage": "1.0"} for i in range(1, n + 1)
        ],
    }


def test_cost_report_help(sbplus: Sbplus) -> None:
    result = sbplus("cost-report", "--help")
    assert result.exit_code == 0
    assert "estimate" in result.output


def test_cost_report_estimate_subcommand_exists(sbplus: Sbplus) -> None:
    result = sbplus("cost-report", "estimate", "--help")
    assert result.exit_code == 0
    assert "--portfolio" in result.output
    assert "--exante-request-id" in result.output


class TestCostReportPortfolioEnvSupport:
    def test_env_supplies_portfolio_when_flag_absent(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = serve.on("GET", _COST_REPORT, json=_report_with_n_positions(1))

        result = sbplus(
            "cost-report",
            "estimate",
            "--exante-request-id",
            "E1",
            env={"SMARTBROKER_PORTFOLIO": "P-ENV"},
        )

        assert result.exit_code == 0, result.output
        assert [req.url.path for req in route.requests] == [
            f"{B2B}/portfolios/P-ENV/orders/costreport/E1"
        ]

    def test_explicit_flag_overrides_env(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = serve.on("GET", _COST_REPORT, json=_report_with_n_positions(1))

        result = sbplus(
            "cost-report",
            "estimate",
            "--portfolio",
            "P-FLAG",
            "--exante-request-id",
            "E1",
            env={"SMARTBROKER_PORTFOLIO": "P-ENV"},
        )

        assert result.exit_code == 0, result.output
        assert [req.url.path for req in route.requests] == [
            f"{B2B}/portfolios/P-FLAG/orders/costreport/E1"
        ]

    def test_help_advertises_portfolio_env_var(self, sbplus: Sbplus) -> None:
        result = sbplus("cost-report", "estimate", "--help")

        assert result.exit_code == 0
        assert "SMARTBROKER_PORTFOLIO" in result.output


class TestCostReportDetailFormat:
    def test_detail_renders_report_once_with_multiple_positions(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        serve.on("GET", _COST_REPORT, json=_report_with_n_positions(3))

        result = sbplus(
            "--output",
            "detail",
            "cost-report",
            "estimate",
            "--portfolio",
            "P1",
            "--exante-request-id",
            "E1",
        )

        assert result.exit_code == 0, result.output
        assert result.stdout.count("Order Data") == 1
        assert result.stdout.count("Costs") == 1


class TestCostReportTableFormat:
    def test_table_lists_one_row_per_cost_position(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        serve.on("GET", _COST_REPORT, json=_report_with_n_positions(2))

        result = sbplus(
            "-o",
            "table",
            "cost-report",
            "estimate",
            "--portfolio",
            "P1",
            "--exante-request-id",
            "E1",
        )

        assert result.exit_code == 0, result.output
        for header in ("Type", "Amount", "Percentage"):
            assert header in result.stdout
        assert "1.00" in result.stdout
        assert "2.00" in result.stdout

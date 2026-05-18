"""Unit tests for the _output helper module (not CLI-surface tests)."""

from typing import Any

import pytest
from pydantic import BaseModel
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._output import (
    ColumnDef,
    ListView,
    print_info,
    render_detail,
    render_json,
    render_list,
)
from smartbroker_plus_sdk._cli._output_format import OutputFormat


class _PydanticModel(BaseModel):
    name: str


class _PydanticValueModel(BaseModel):
    value: str


def _make_cli_ctx(output_format: OutputFormat = OutputFormat.TABLE) -> CliContext:
    return CliContext(output_format=output_format)


def test_output_format_values() -> None:
    assert OutputFormat.TABLE.value == "table"
    assert OutputFormat.WIDE.value == "wide"
    assert OutputFormat.DETAIL.value == "detail"
    assert OutputFormat.JSON.value == "json"


def test_column_def_creation() -> None:
    col = ColumnDef("Name", lambda x: x)
    assert col.header == "Name"
    assert col.accessor("test") == "test"


def test_list_view_carries_columns_and_detail() -> None:
    called: list[str] = []
    view: ListView[dict[str, Any]] = ListView(
        title="Thing",
        standard=(ColumnDef("ID", lambda r: r["id"]),),
        wide=(ColumnDef("Name", lambda r: r["name"]),),
        detail=lambda rec: called.append(str(rec["id"])),
    )
    assert view.title == "Thing"
    assert len(view.standard) == 1
    assert view.detail is not None
    view.detail({"id": 7, "name": "seven"})
    assert called == ["7"]


def test_render_list_table_format(capsys: pytest.CaptureFixture[str]) -> None:
    cli_ctx = _make_cli_ctx(output_format=OutputFormat.TABLE)
    rows = [{"id": 1, "name": "a"}, {"id": 2, "name": "b"}]
    view: ListView[dict[str, Any]] = ListView(
        title="Items",
        standard=(
            ColumnDef("ID", lambda r: r["id"]),
            ColumnDef("Name", lambda r: r["name"]),
        ),
    )

    render_list(cli_ctx, rows, total=2, view=view)

    captured = capsys.readouterr()
    assert "Items" in captured.out
    assert "1" in captured.out
    assert "2" in captured.out


def test_render_list_json_format(capsys: pytest.CaptureFixture[str]) -> None:
    cli_ctx = _make_cli_ctx(output_format=OutputFormat.JSON)
    rows = [{"id": 1}]
    view: ListView[dict[str, Any]] = ListView(
        title="Things", standard=(ColumnDef("ID", lambda r: r["id"]),)
    )

    render_list(cli_ctx, rows, total=1, view=view)

    captured = capsys.readouterr()
    assert "1" in captured.out


def test_render_detail_invokes_detail_callable(
    capsys: pytest.CaptureFixture[str],
) -> None:
    called: list[int] = []
    cli_ctx = _make_cli_ctx(output_format=OutputFormat.DETAIL)
    view: ListView[dict[str, Any]] = ListView(
        title="X",
        standard=(ColumnDef("ID", lambda r: r["id"]),),
        detail=lambda rec: called.append(rec["id"]),
    )

    render_detail(cli_ctx, {"id": 9}, view=view)

    assert called == [9]


def test_render_json_pydantic_model(capsys: pytest.CaptureFixture[str]) -> None:
    render_json(_PydanticModel(name="alice"))

    captured = capsys.readouterr()
    assert "alice" in captured.out


def test_render_json_primitive_fallback(capsys: pytest.CaptureFixture[str]) -> None:
    render_json(42)

    captured = capsys.readouterr()
    assert "42" in captured.out


def test_render_detail_pydantic_model_no_renderer(
    capsys: pytest.CaptureFixture[str],
) -> None:
    cli_ctx = _make_cli_ctx(output_format=OutputFormat.DETAIL)
    view: ListView[Any] = ListView(
        title="X", standard=(ColumnDef("V", lambda r: r.value),)
    )

    render_detail(cli_ctx, _PydanticValueModel(value="hello"), view=view)

    captured = capsys.readouterr()
    assert "hello" in captured.out


def test_render_detail_dict_no_renderer(capsys: pytest.CaptureFixture[str]) -> None:
    cli_ctx = _make_cli_ctx(output_format=OutputFormat.DETAIL)
    view: ListView[Any] = ListView(
        title="X", standard=(ColumnDef("K", lambda r: r["k"]),)
    )

    render_detail(cli_ctx, {"k": "v"}, view=view)

    captured = capsys.readouterr()
    assert "v" in captured.out


def test_print_info(capsys: pytest.CaptureFixture[str]) -> None:
    print_info("status update")

    captured = capsys.readouterr()
    assert "status update" in captured.err

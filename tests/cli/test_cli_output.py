"""Unit tests for the _output helper module (not CLI-surface tests)."""

from smartbroker_plus_api._cli._output import ColumnDef
from smartbroker_plus_api._cli._output_format import OutputFormat


def test_output_format_values() -> None:
    assert OutputFormat.TABLE.value == "table"
    assert OutputFormat.WIDE.value == "wide"
    assert OutputFormat.DETAIL.value == "detail"
    assert OutputFormat.JSON.value == "json"


def test_column_def_creation() -> None:
    col = ColumnDef("Name", lambda x: x)
    assert col.header == "Name"
    assert col.accessor("test") == "test"

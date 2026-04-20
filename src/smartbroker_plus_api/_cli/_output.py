"""Shared rendering primitives for CLI output."""

import json
from typing import Any, Callable, NamedTuple, Optional, Sequence

from rich.console import Console
from rich.table import Table

from smartbroker_plus_api._cli._output_format import OutputFormat

_console = Console()
_err_console = Console(stderr=True)


class ColumnDef(NamedTuple):
    """Definition of a table column."""

    header: str
    accessor: Callable[[Any], Any]


def render_table(
    rows: Sequence[Any],
    columns: Sequence[ColumnDef],
    *,
    title: Optional[str] = None,
) -> None:
    """Render items as a Rich table."""
    table = Table(title=title)
    for col in columns:
        table.add_column(col.header)
    for row_item in rows:
        table.add_row(*(str(col.accessor(row_item)) for col in columns))
    _console.print(table)


def render_json(source: Any) -> None:
    """Render source as JSON to stdout."""
    if hasattr(source, "model_dump"):
        dumped = source.model_dump(mode="json", by_alias=True)
    elif isinstance(source, list):
        dumped = [
            (
                entry.model_dump(mode="json", by_alias=True)
                if hasattr(entry, "model_dump")
                else entry
            )
            for entry in source
        ]
    else:
        dumped = source
    _console.print_json(json.dumps(dumped, default=str))


def render_detail(
    source: Any, renderer: Optional[Callable[[Any], None]] = None
) -> None:
    """Render a single item in detail format."""
    if renderer is not None:
        renderer(source)
        return
    if hasattr(source, "model_dump"):
        fields = source.model_dump(mode="json", by_alias=True)
    elif isinstance(source, dict):
        fields = source
    else:
        fields = {"value": str(source)}
    for field_key, field_val in fields.items():
        _console.print(f"[bold]{field_key}:[/bold] {field_val}")


def render(
    output_format: OutputFormat,
    source: Any,
    columns: Sequence[ColumnDef],
    *,
    title: Optional[str] = None,
    wide_columns: Optional[Sequence[ColumnDef]] = None,
    detail_renderer: Optional[Callable[[Any], None]] = None,
) -> None:
    """Dispatch to the appropriate renderer based on output format."""
    rows = source if isinstance(source, list) else [source]

    if output_format == OutputFormat.JSON:
        render_json(source)
    elif output_format == OutputFormat.DETAIL:
        for single_item in rows:
            render_detail(single_item, renderer=detail_renderer)
    elif output_format == OutputFormat.WIDE:
        all_cols = list(columns) + list(wide_columns or [])
        render_table(rows, all_cols, title=title)
    else:
        render_table(rows, columns, title=title)


def print_success(message: str) -> None:
    """Print a success message to stderr."""
    _err_console.print(f"[bold green]✓[/bold green] {message}")


def print_error(message: str) -> None:
    """Print an error message to stderr."""
    _err_console.print(f"[bold red]✗[/bold red] {message}")


def print_info(message: str) -> None:
    """Print an informational message to stderr."""
    _err_console.print(f"[dim]{message}[/dim]")

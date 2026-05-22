"""Shared rendering primitives for CLI output."""

import json
from dataclasses import dataclass, field
from typing import (
    TYPE_CHECKING,
    Any,
    Callable,
    Generic,
    NamedTuple,
    Optional,
    Sequence,
    TypeVar,
)

from rich.console import Console
from rich.table import Table

from smartbroker_plus_sdk._cli._output_format import OutputFormat

if TYPE_CHECKING:
    from smartbroker_plus_sdk._cli._context import CliContext

_console = Console()
_err_console = Console(stderr=True)

ModelT = TypeVar("ModelT")


class ColumnDef(NamedTuple):
    """Definition of a table column."""

    header: str
    accessor: Callable[[Any], Any]


@dataclass(frozen=True)
class ListView(Generic[ModelT]):
    """Declarative bundle of columns and detail renderer for a model."""

    title: str
    standard: Sequence[ColumnDef]
    wide: Sequence[ColumnDef] = field(default_factory=tuple)
    detail: Optional[Callable[[ModelT], None]] = None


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


def _render_item_detail(
    source: Any, renderer: Optional[Callable[[Any], None]] = None
) -> None:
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
            _render_item_detail(single_item, renderer=detail_renderer)
    elif output_format == OutputFormat.WIDE:
        all_cols = list(columns) + list(wide_columns or [])
        render_table(rows, all_cols, title=title)
    else:
        render_table(rows, columns, title=title)


def render_list(
    cli_ctx: "CliContext",
    rows: Sequence[Any],
    total: Optional[int],
    view: "ListView[Any]",
) -> None:
    """Render a paginated list using a ListView declaration."""
    suffix = f" ({total} total)" if total else ""
    render(
        cli_ctx.output_format,
        list(rows),
        view.standard,
        title=f"{view.title}{suffix}",
        wide_columns=view.wide,
        detail_renderer=view.detail,
    )


def render_detail(
    cli_ctx: "CliContext",
    record: Any,
    *,
    view: "ListView[Any]",
) -> None:
    """Render a single item using a ListView declaration."""
    render(
        cli_ctx.output_format,
        record,
        view.standard,
        title=view.title,
        wide_columns=view.wide,
        detail_renderer=view.detail,
    )


def print_success(message: str) -> None:
    """Print a success message to stderr."""
    _err_console.print(f"[bold green]✓[/bold green] {message}")


def print_error(message: str) -> None:
    """Print an error message to stderr."""
    _err_console.print(f"[bold red]✗[/bold red] {message}")


def print_info(message: str) -> None:
    """Print an informational message to stderr."""
    _err_console.print(f"[dim]{message}[/dim]")

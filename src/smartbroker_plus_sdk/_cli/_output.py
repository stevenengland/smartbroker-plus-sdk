"""Shared rendering primitives for CLI output."""

import json
from dataclasses import dataclass, field
from collections.abc import Callable, Sequence
from typing import (
    TYPE_CHECKING,
    Any,
    Generic,
    NamedTuple,
    NoReturn,
    Optional,
    TypeVar,
)

import typer
from pydantic import BaseModel
from rich.console import Console
from rich.table import Table
from rich.text import Text

from smartbroker_plus_sdk._cli._output_format import OutputFormat

if TYPE_CHECKING:
    from smartbroker_plus_sdk._cli._context import CliContext

_console = Console()
_err_console = Console(stderr=True)

ModelT = TypeVar("ModelT")


def stdout_is_tty() -> bool:
    """Return True when stdout is a real terminal.

    The one probe the CLI asks about stdout: it picks the default output
    format, and whether JSON is highlighted or written plain. It asks the
    stream itself, never Rich, whose ``is_terminal`` answers yes on a pipe
    whenever ``FORCE_COLOR`` or ``TTY_COMPATIBLE`` is set. No stream at
    all, as after ``>&-``, is no terminal.
    """
    # Click annotates a TextIO but hands back None when the stream is missing.
    isatty = getattr(typer.get_text_stream("stdout"), "isatty", None)
    return isatty is not None and bool(isatty())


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
    """Render source as JSON to stdout.

    Highlighted on a terminal; anywhere else plain text, whatever
    ``FORCE_COLOR`` says, so a pipe or a file can parse it. A reader that
    has gone ends the run quietly with exit 1, as Rich does for its own
    writes.
    """
    if hasattr(source, "model_dump"):
        dumped = source.model_dump(mode="json", by_alias=True)
    elif isinstance(source, list):
        dumped = [entry.model_dump(mode="json", by_alias=True) for entry in source]
    else:
        dumped = source
    document = json.dumps(dumped, default=str, indent=2, ensure_ascii=False)
    if stdout_is_tty():
        _console.print_json(document)
        return
    try:
        typer.echo(document)
    except BrokenPipeError:
        _console.on_broken_pipe()


def _render_item_detail(
    source: Any, renderer: Optional[Callable[[Any], None]] = None
) -> None:
    if renderer is not None:
        renderer(source)
        return
    fields = source.model_dump(mode="json", by_alias=True)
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
    rows: Sequence[BaseModel],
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
    """Print an error message to stderr.

    The message is printed literally: brackets in a file name, an alias or an
    OS error are never read as Rich markup.
    """
    _err_console.print(Text.assemble(("✗", "bold red"), " ", message))


def exit_with_error(message: str) -> NoReturn:
    """Print ``message`` as :func:`print_error` does and exit 1."""
    print_error(message)
    raise typer.Exit(1)

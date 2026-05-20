"""Exchange Mapping CLI subcommands — list."""

import typer

from smartbroker_plus_sdk._cli._client_factory import make_client
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._error_handler import cli_error_handler
from smartbroker_plus_sdk._cli._factory import make_group
from smartbroker_plus_sdk._cli._output import ColumnDef, ListView, render_list
from smartbroker_plus_sdk import ExchangeMapping

exchange_mapping_app = make_group(help="Exchange mapping commands.")

EXCHANGE_MAPPING_VIEW: ListView[ExchangeMapping] = ListView(
    title="Exchange Mappings",
    standard=(
        ColumnDef("Coperitus Code", lambda row: row.coperitus_naming),
        ColumnDef("Ariva Code", lambda row: row.ariva_naming),
        ColumnDef("Name", lambda row: row.name),
    ),
)


@exchange_mapping_app.command(name="list")
@cli_error_handler
def list_exchange_mappings(ctx: typer.Context) -> None:
    """List all exchange mappings."""
    cli_ctx: CliContext = ctx.obj
    client = make_client(cli_ctx)
    mapping_list = client.exchange_mapping.list()
    render_list(
        cli_ctx,
        mapping_list.entries,
        total=len(mapping_list.entries),
        view=EXCHANGE_MAPPING_VIEW,
    )

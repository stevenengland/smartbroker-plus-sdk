"""Health CLI subcommand — check API availability."""

import typer

from smartbroker_plus_sdk._cli._client_factory import make_client
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._error_handler import cli_error_handler
from smartbroker_plus_sdk._cli._factory import make_group
from smartbroker_plus_sdk._cli._output import print_success

health_app = make_group(help="Health commands.")


@health_app.command(name="check")
@cli_error_handler
def check_health(ctx: typer.Context) -> None:
    """Probe the Smartbroker+ API and report reachability."""
    cli_ctx: CliContext = ctx.obj
    client = make_client(cli_ctx)
    client.health.check()
    print_success("API is reachable")

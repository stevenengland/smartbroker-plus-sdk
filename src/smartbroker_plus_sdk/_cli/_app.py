"""Root CLI application — wires together all command groups."""

import sys
from typing import Optional, Sequence

import typer

from smartbroker_plus_sdk._cli._account_transactions_cmd import account_transactions_app
from smartbroker_plus_sdk._cli._exchange_mapping_cmd import exchange_mapping_app
from smartbroker_plus_sdk._cli._auth_cmd import auth_app
from smartbroker_plus_sdk._cli._auth_refresh_cmd import refresh as auth_refresh
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._cost_report_cmd import cost_report_app
from smartbroker_plus_sdk._cli._environments import Environment
from smartbroker_plus_sdk._cli._health_cmd import health_app
from smartbroker_plus_sdk._cli._logging_setup import configure_cli_logging
from smartbroker_plus_sdk._cli._marketstate_cmd import marketstate_app
from smartbroker_plus_sdk._cli._orders_cmd import orders_app
from smartbroker_plus_sdk._cli._output import stdout_is_tty
from smartbroker_plus_sdk._cli._output_format import OutputFormat
from smartbroker_plus_sdk._cli._portfolios_cmd import portfolios_app
from smartbroker_plus_sdk._cli._positions_cmd import positions_app
from smartbroker_plus_sdk._cli._profile_cmd import profile_app
from smartbroker_plus_sdk._cli._tradeability_cmd import tradeability_app
from smartbroker_plus_sdk._cli._version import exit_with_version

auth_app.command()(auth_refresh)


def _validate_environment_option(
    ctx: typer.Context,
    cli_param: typer.CallbackParam,
    raw_value: str,
) -> str:
    """Validate --env at parse time; empty string is accepted (means 'not set')."""
    if not raw_value:
        return raw_value
    try:
        Environment(raw_value)
    except ValueError:
        valid = ", ".join(env_item.value for env_item in Environment)
        raise typer.BadParameter(
            f"'{raw_value}' is not a valid environment. Choose from: {valid}",
            param_hint="'--env'",
        )
    return raw_value


app = typer.Typer(
    name="sbplus",
    help="Smartbroker+ CLI — interact with the Smartbroker+ B2B API.",
    no_args_is_help=True,
)

app.add_typer(account_transactions_app, name="account-transactions")
app.add_typer(auth_app, name="auth")
app.add_typer(exchange_mapping_app, name="exchange-mapping")
app.add_typer(orders_app, name="orders")
app.add_typer(portfolios_app, name="portfolios")
app.add_typer(positions_app, name="positions")
app.add_typer(tradeability_app, name="tradeability")
app.add_typer(cost_report_app, name="cost-report")
app.add_typer(health_app, name="health")
app.add_typer(marketstate_app, name="marketstate")
app.add_typer(profile_app, name="profile")


@app.callback()
def main(
    ctx: typer.Context,
    output: OutputFormat = typer.Option(
        OutputFormat.TABLE,
        "-o",
        "--output",
        help="Output format.",
        envvar="SMARTBROKER_OUTPUT",
    ),
    cache_dir: str | None = typer.Option(
        None,
        "--cache-dir",
        help="Token cache directory.",
        envvar="SMARTBROKER_CACHE_DIR",
    ),
    verbose: int = typer.Option(
        0,
        "-v",
        "--verbose",
        count=True,
        help=(
            "Increase verbosity: -v info, -vv debug (full wire dump), "
            "-vvv trace (unlimited bodies). "
            "Env var SBP_LOG=info|debug|trace applies the same tiers "
            "when no -v flag is given; -v count wins when both are set."
        ),
    ),
    base_url: str = typer.Option(
        "",
        "--base-url",
        help="API base URL.",
        envvar="SMARTBROKER_BASE_URL",
    ),
    environment: str = typer.Option(
        "",
        "--env",
        help=(
            "Deployment environment (sand or prod) that 'auth login' logs in"
            " to. API commands and 'auth logout', 'auth refresh' and"
            " 'auth status' refuse one that differs from their credential's;"
            " 'auth status --all', 'auth list' and 'auth use' do not. With"
            " --auth-base-url, the server is the one --auth-base-url names."
        ),
        envvar="SMARTBROKER_ENV",
        callback=_validate_environment_option,
        is_eager=False,
    ),
    auth_base_override: str = typer.Option(
        "",
        "--auth-base-url",
        help=(
            "Custom authorization server that 'auth login' logs in to, in"
            " place of the one --env names. When both are given, the server"
            " is the one --auth-base-url names. API commands and 'auth logout',"
            " 'auth refresh' and 'auth status' refuse one that differs from"
            " their credential's; 'auth status --all', 'auth list' and"
            " 'auth use' do not."
        ),
        envvar="SMARTBROKER_AUTH_BASE_URL",
    ),
    client_id: str = typer.Option(
        "",
        "--client-id",
        help="OAuth2 client ID.",
        envvar="SMARTBROKER_CLIENT_ID",
    ),
    client_secret: str = typer.Option(
        "",
        "--client-secret",
        help=(
            "OAuth2 client secret. 'auth login' binds it to the credential it"
            " names when it authenticates with it, and 'auth refresh"
            " --rotate-client-secret' once the server accepts it; every other"
            " command that authenticates refuses one that is not its"
            " credential's cached secret."
        ),
        envvar="SMARTBROKER_CLIENT_SECRET",
    ),
    redirect_uri: str = typer.Option(
        "",
        "--redirect-uri",
        help=(
            "OAuth2 redirect URI. Defaults to the loopback URI registered for"
            " the resolved environment."
        ),
        envvar="SMARTBROKER_REDIRECT_URI",
    ),
    timeout: float = typer.Option(
        30.0,
        "--timeout",
        help="HTTP request timeout in seconds.",
        envvar="SMARTBROKER_TIMEOUT",
    ),
    non_interactive: bool = typer.Option(
        False,
        "--non-interactive",
        help=(
            "Disable interactive prompts and the automatic browser re-login:"
            " an ended session exits 11 instead. An explicit 'auth login'"
            " still opens a browser."
        ),
        envvar="SMARTBROKER_NON_INTERACTIVE",
    ),
    version: bool = typer.Option(
        False,
        "--version",
        help="Show the installed sbplus version and Python runtime, then exit.",
        callback=exit_with_version,
        is_eager=True,
    ),
) -> None:
    """Global options for the Smartbroker+ CLI."""
    configure_cli_logging(verbose)
    output_source = ctx.get_parameter_source("output")
    if (
        output_source is not None
        and output_source.name == "DEFAULT"
        and not stdout_is_tty()
    ):
        output = OutputFormat.JSON
    ctx.obj = CliContext(
        base_url=base_url,
        environment=environment,
        auth_base_override=auth_base_override,
        client_id=client_id,
        client_secret=client_secret,
        redirect_uri=redirect_uri,
        cache_dir=cache_dir,
        output_format=output,
        timeout=timeout,
        verbose=verbose,
        non_interactive=non_interactive,
    )


def run_cli(argv: Optional[Sequence[str]] = None) -> None:
    """Invoke the CLI; the single seam through which the console script enters.

    Args:
        argv: Command-line tokens excluding the program name; defaults to
            ``sys.argv[1:]``.
    """
    args = sys.argv[1:] if argv is None else list(argv)
    app(args=args, prog_name="sbplus")

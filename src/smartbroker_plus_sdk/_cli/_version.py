"""The ``--version`` report: installed distribution metadata and runtime."""

import platform
from importlib import metadata

import typer

_DISTRIBUTION = "smartbroker-plus-sdk"


def version_report() -> str:
    """Build the two-line version report.

    Returns:
        ``sbplus <version>`` from the installed distribution metadata, or
        ``sbplus unknown`` when it is missing, followed by the Python runtime
        and platform.
    """
    try:
        installed = metadata.version(_DISTRIBUTION)
    except metadata.PackageNotFoundError:
        installed = "unknown"
    runtime = (
        f"Python {platform.python_version()}"
        f" ({platform.python_implementation()}) on {platform.platform()}"
    )
    return f"sbplus {installed}\n{runtime}"


def exit_with_version(ctx: typer.Context, requested: bool) -> None:
    """Print the version report and finish the run, when ``--version`` is set.

    Args:
        ctx: The click context; shell completion parses resiliently and must
            not print anything.
        requested: Whether ``--version`` was given.

    Raises:
        Exit: Always, with code 0, once the report is printed.
    """
    if not requested or ctx.resilient_parsing:
        return
    typer.echo(version_report())
    raise typer.Exit()

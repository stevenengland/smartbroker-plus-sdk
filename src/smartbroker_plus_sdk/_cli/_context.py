"""CLI context dataclass — shared state passed via typer.Context.obj."""

from dataclasses import dataclass
from typing import Optional

from smartbroker_plus_sdk._cli._output_format import OutputFormat


@dataclass(frozen=True)
class CliContext:
    """Global CLI options resolved from flags, env vars, and defaults."""

    base_url: str = ""
    environment: str = ""
    auth_base_override: str = ""
    api_key: str = ""
    client_id: str = ""
    client_secret: str = ""
    redirect_uri: str = "http://127.0.0.1:8765/callback"
    cache_dir: Optional[str] = None
    output_format: OutputFormat = OutputFormat.TABLE
    timeout: float = 30.0
    verbose: int = 0
    non_interactive: bool = False

"""Output format enum for the CLI."""

from enum import Enum


class OutputFormat(str, Enum):
    """Supported CLI output formats."""

    TABLE = "table"
    WIDE = "wide"
    DETAIL = "detail"
    JSON = "json"

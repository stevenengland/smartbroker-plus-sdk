"""Print SDK warning records the way the CLI prints its own warnings."""

import logging

import typer


class StderrWarningHandler(logging.Handler):
    """Echo each record to stderr as ``Warning: <message>``.

    Writes through ``typer.echo`` at emit time, so the record goes to
    whatever stderr the command runs with, as every CLI notice does.
    """

    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.setFormatter(logging.Formatter("Warning: %(message)s"))

    def emit(self, record: logging.LogRecord) -> None:
        """Write ``record`` to stderr.

        Args:
            record: The log record to print.
        """
        try:
            typer.echo(self.format(record), err=True)
        except Exception:
            self.handleError(record)

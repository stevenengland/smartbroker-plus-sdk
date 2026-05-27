"""CLI-internal exceptions.

Houses exception types raised from inside command bodies and lifecycle
helpers. These are deliberately CLI-only and are not re-exported from
the public ``smartbroker_plus_sdk`` or ``smartbroker_plus_sdk.exceptions``
surfaces.
"""

from smartbroker_plus_sdk._cli._not_configured_error import NotConfiguredError


class CliConfigurationError(NotConfiguredError):
    """The CLI cannot proceed because required configuration is missing.

    Distinct from ``typer.BadParameter``, which is reserved for
    parse-time option validation. Subclass of ``NotConfiguredError`` so
    existing exit-code handling (exit code 2) and ``isinstance``
    checks continue to work; the error handler routes
    ``CliConfigurationError`` through the labelled Rich panel pipeline
    rather than the bare ``NotConfiguredError`` message path.
    """

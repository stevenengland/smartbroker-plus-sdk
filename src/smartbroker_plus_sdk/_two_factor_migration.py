"""The release switch for the vendor's two-factor migration.

The vendor is expected to fold two-factor authorisation into the login
flow, at which point the SDK's per-request ``X-2FA-TOKEN`` step has to
stop on short notice. Every seam that has to change then reads this one
constant, so the flip is a one-token edit to a single line rather than a
sweep across the transport and the CLI.

The switch is internal on purpose: it is a release decision, not a
runtime one. Nothing reads it from the environment, no client
constructor takes it, and no CLI flag exposes it.

The deprecation the flip announces is spelled out here too. Both the
Python surface and the CLI have several entry points reaching for the
same retired feature, so the wording lives beside the switch that
governs it rather than being restated in each of them.
"""

import warnings

TWO_FACTOR_ENABLED = True

# ``warnings.warn`` reports the helper's own frame at 1 and the entry point
# that called it at 2, so the caller who reached for the retired feature is
# at 3. Mirrors ``_API_KEY_DEPRECATION``'s stacklevel in ``_client.py``.
_CALLER_STACKLEVEL = 3

TWO_FACTOR_DEPRECATION = (
    "Two-factor authorisation is deprecated: the vendor is folding the second "
    "factor into the login flow, after which the SDK no longer sends the "
    "X-2FA-TOKEN header. The 2FA clients, token sources and client seams are "
    "retained only for backward compatibility and will be removed in 1.0."
)

TWO_FACTOR_CLI_DEPRECATION = (
    "Warning: the 2FA commands and --2fa-token are deprecated and ignored. "
    "The second factor now travels with the login flow, so no 2FA token is "
    "minted, cached or sent. They will be removed in 1.0."
)


def warn_two_factor_deprecated() -> None:
    """Announce the 2FA removal from an executable entry point.

    Silent while the switch is on, so the release that prepares the
    deprecation emits no new warning. Once the vendor trigger flips the
    switch, every entry point that still reaches for the retired feature
    says so, pointing at its own caller rather than at this module.
    """
    if TWO_FACTOR_ENABLED:
        return
    warnings.warn(
        TWO_FACTOR_DEPRECATION,
        DeprecationWarning,
        stacklevel=_CALLER_STACKLEVEL,
    )

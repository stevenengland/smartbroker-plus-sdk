"""The release switch for the vendor's two-factor migration.

The vendor is expected to fold two-factor authorisation into the login
flow, at which point the SDK's per-request ``X-2FA-TOKEN`` step has to
stop on short notice. Every seam that has to change then reads this one
constant, so the flip is a one-token edit to a single line rather than a
sweep across the transport and the CLI.

The switch is internal on purpose: it is a release decision, not a
runtime one. Nothing reads it from the environment, no client
constructor takes it, and no CLI flag exposes it.
"""

TWO_FACTOR_ENABLED = True

"""Structural Protocols for 2FA token providers.

Defines the sync and async provider shapes that the
TwoFactorGuardedHttpTransport depends on. TwoFactorClient and
AsyncTwoFactorClient satisfy these Protocols structurally.
"""

from typing import Protocol


class TwoFactorProvider(Protocol):
    """Structural Protocol for a sync 2FA token provider."""

    def acquire_approved_token(
        self,
        bearer_token: str,
        poll_interval: float = ...,
        timeout: float = ...,
    ) -> str:
        """Create a 2FA token and block until it is approved.

        Args:
            bearer_token: OAuth2 access token used to authenticate the request.
            poll_interval: Seconds between status polls.
            timeout: Maximum seconds to wait for approval.

        Returns:
            The approved 2FA token ID.
        """
        ...  # noqa: WPS428


class AsyncTwoFactorProvider(Protocol):
    """Structural Protocol for an async 2FA token provider."""

    async def acquire_approved_token(
        self,
        bearer_token: str,
        poll_interval: float = ...,
        timeout: float = ...,
    ) -> str:
        """Create a 2FA token and wait until it is approved.

        Args:
            bearer_token: OAuth2 access token used to authenticate the request.
            poll_interval: Seconds between status polls.
            timeout: Maximum seconds to wait for approval.

        Returns:
            The approved 2FA token ID.
        """
        ...  # noqa: WPS428

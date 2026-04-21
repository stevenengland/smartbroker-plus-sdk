"""Retry policy configuration and helpers for HTTP transport."""

from dataclasses import dataclass


@dataclass(frozen=True)
class RetryPolicy:
    """Configuration for retry behavior with exponential backoff.

    Args:
        max_retries: Maximum number of retry attempts after the initial request.
        base_delay: Initial delay in seconds before the first retry.
        max_delay: Upper bound for the backoff delay in seconds.
    """

    max_retries: int = 3
    base_delay: float = 1.0
    max_delay: float = 60.0

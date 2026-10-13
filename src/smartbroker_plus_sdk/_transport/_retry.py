"""Retry policy configuration and helpers for HTTP transport."""

from dataclasses import dataclass


@dataclass(frozen=True)
class RetryPolicy:
    """Configuration for retry behavior with exponential backoff.

    Args:
        max_retries: Maximum number of retry attempts after the initial request.
        base_delay: Initial delay in seconds before the first retry.
        max_delay: Upper bound for the backoff delay in seconds.

    Raises:
        ValueError: If ``max_retries`` is negative.
    """

    max_retries: int = 3
    base_delay: float = 1.0
    max_delay: float = 60.0

    def __post_init__(self) -> None:
        if self.max_retries < 0:
            raise ValueError(
                f"max_retries must not be negative, got {self.max_retries}"
            )

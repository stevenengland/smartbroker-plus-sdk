"""NotConfiguredError — raised when no active account is configured."""


class NotConfiguredError(Exception):
    """No account is configured or no active account is selected.

    Carries a single remediation message — the caller decides which
    variant to embed.
    """

    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)

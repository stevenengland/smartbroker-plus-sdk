"""Mute the V1 account-transactions deprecation where a test exercises it on purpose.

The warning itself is asserted in
``tests/resources/test_account_transactions_deprecation.py``; every other
caller of the V1 method is exercising the request it makes, and a warning
summary that carries known-expected noise trains readers to skim past the
entries that matter.

The filter is scoped to this one message rather than to ``DeprecationWarning``
as a category, so an unrelated deprecation raised beneath the same call still
reaches the summary. The message is recognised by its opening clause, the
part that names the deprecated method and endpoint.
"""

import re
import warnings
from collections.abc import Generator
from contextlib import contextmanager

V1_DEPRECATION_PREFIX = (
    "get_account_transactions reads the V1 account-transactions endpoint"
)
V1_DEPRECATION_PATTERN = re.escape(V1_DEPRECATION_PREFIX)


@contextmanager
def v1_deprecation_muted() -> Generator[None]:
    """Suppress exactly the V1 account-transactions deprecation message."""
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore",
            message=V1_DEPRECATION_PATTERN,
            category=DeprecationWarning,
        )
        yield

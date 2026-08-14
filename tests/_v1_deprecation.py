"""Mute the V1 account-transactions deprecation where a test exercises it on purpose.

The warning itself is asserted in
``tests/resources/test_account_transactions_deprecation.py``; every other
caller of the V1 method is exercising the request it makes, and a warning
summary that carries known-expected noise trains readers to skim past the
entries that matter.

The filter is scoped to this one message rather than to ``DeprecationWarning``
as a category, so an unrelated deprecation raised beneath the same call still
reaches the summary.
"""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

import re
import warnings
from collections.abc import Generator
from contextlib import contextmanager

from smartbroker_plus_sdk._resources._account_transactions_requests import (  # private-import-allow: test-suite-internal helper
    _V1_DEPRECATION,
)

_MESSAGE_PATTERN = re.escape(_V1_DEPRECATION)


@contextmanager
def v1_deprecation_muted() -> Generator[None]:
    """Suppress exactly the V1 account-transactions deprecation message."""
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore",
            message=_MESSAGE_PATTERN,
            category=DeprecationWarning,
        )
        yield

"""What a conditional write of the token cache did."""

import enum


class ReplaceOutcome(enum.Enum):
    """The result of ``FileTokenCache._replace_if``.

    A caller that skipped its write needs to know why: a row another
    command replaced still holds a working credential, a removed one holds
    nothing.
    """

    SAVED = "saved"
    """The token was written."""

    ROW_CHANGED = "row_changed"
    """Another writer replaced the row meanwhile; it was kept."""

    ROW_GONE = "row_gone"
    """The row was removed meanwhile, as by a logout; nothing was written."""

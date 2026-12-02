"""The value a token row reads as when it is there but does not parse."""

import enum


class UnparsableRow(enum.Enum):
    """A row held under the key whose content is no token.

    :meth:`FileTokenCache.read_row
    <smartbroker_plus_sdk.FileTokenCache.read_row>` returns this, a token, or
    ``None`` for no row at all. Nothing can be sent with such a row, but it is
    there to remove.
    """

    ROW = "unparsable"

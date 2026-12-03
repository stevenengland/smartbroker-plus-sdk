"""A connection reader that another thread can cut off on every platform."""

import io
import socket
import threading
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from _typeshed import (  # private-import-allow: stdlib stub type, typing only
        WriteableBuffer,
    )


class CuttableReader(io.RawIOBase):
    """Reads a connection in short waits, and gives up once it is cut off.

    Shutting a socket down from another thread wakes a read blocked on it on
    Linux and macOS, but not on Windows, so a silent connection there would
    keep its reader waiting however long ago it was cut off. Bounding each
    wait with a socket timeout works everywhere: the reader wakes at least
    every ``wait`` seconds, checks ``cut_off``, and raises ``TimeoutError``
    once it is set, which the HTTP handler treats as a request timeout.

    Args:
        connection: The accepted connection to read from.
        cut_off: Set by whoever decides the connection has had its time.
        wait: The longest a single wait may last, in seconds.
    """

    def __init__(
        self, connection: socket.socket, cut_off: threading.Event, wait: float
    ) -> None:
        super().__init__()
        self._connection = connection
        self._cut_off = cut_off
        self._wait = wait

    def readable(self) -> bool:
        """Report that the reader can be read from."""
        return True

    def readinto(self, buffer: "WriteableBuffer") -> int:
        """Fill ``buffer`` with what the connection sends next.

        Returns:
            How many bytes arrived; 0 once the peer has closed its side.

        Raises:
            TimeoutError: If the connection is cut off before anything arrives.
        """
        previous = self._connection.gettimeout()
        self._connection.settimeout(self._wait)
        received = self._receive(buffer)
        self._connection.settimeout(previous)
        return received

    def _receive(self, buffer: "WriteableBuffer") -> int:
        received = None
        while received is None:
            if self._cut_off.is_set():
                raise TimeoutError("the connection was cut off")
            received = self._attempt(buffer)
        return received

    def _attempt(self, buffer: "WriteableBuffer") -> Optional[int]:
        try:
            return self._connection.recv_into(buffer)
        except TimeoutError:
            return None

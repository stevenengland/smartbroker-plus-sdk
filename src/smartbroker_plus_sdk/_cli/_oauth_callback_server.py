"""HTTP server for the OAuth loopback callback."""

import socket
import socketserver
import sys
from http.server import HTTPServer


class OAuthCallbackServer(HTTPServer):
    """An ``HTTPServer`` that starts listening without resolving its address.

    ``HTTPServer.server_bind`` runs ``socket.getfqdn`` on the bound address
    before activating the socket. On hosts with slow or absent reverse DNS
    that blocks for seconds, and until it returns the callback port refuses
    connections — so a browser redirected there while the lookup is still
    running finds nothing listening. The resolved name only ever populates
    CGI variables, which this server does not emit.

    ``SO_REUSEADDR`` is left off on Windows, where it lets a socket bind a
    port another listener already holds unless that listener demanded
    exclusive use. Callbacks could then reach either one.
    """

    allow_reuse_address = sys.platform != "win32"

    def handle_error(
        self,
        request: socket.socket | tuple[bytes, socket.socket],
        client_address: object,
    ) -> None:
        """Stay silent when a client drops its connection; report anything else.

        Any page can connect to the callback port and reset or abandon the
        connection, and a traceback per connection would let it flood the
        terminal. Anything else is a fault of the listener's own.
        """
        if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            return
        # Kept loud: the handler raises no exception whose message quotes the request.
        super().handle_error(request, client_address)

    def server_bind(self) -> None:
        """Bind the socket, taking the server name from the address itself."""
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name = str(host)
        self.server_port = int(port)

"""HTTP server for the OAuth loopback callback."""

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

    def server_bind(self) -> None:
        """Bind the socket, taking the server name from the address itself."""
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name = str(host)
        self.server_port = int(port)

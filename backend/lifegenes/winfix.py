"""Windows: a server shutdown that hangs once a browser has dropped its connection.

In asyncio's proactor loop (Python 3.12), `_call_connection_lost` shuts the socket down in
a `finally` block. If the peer has already reset the connection, `sock.shutdown` raises
ConnectionResetError ("Exception in callback _ProactorBasePipeTransport._call_connection_lost")
and the rest of the block is skipped, `server._detach()` among it. The server then counts
the connection as open forever, and `Server.wait_closed()`, which uvicorn awaits when it
shuts down (Ctrl+C, --reload), never returns. The patch ignores OSError from shutdown, so
the socket is closed and the server detached as usual.
"""
import socket
import sys


def _call_connection_lost(self, exc):
    if self._called_connection_lost:
        return
    try:
        self._protocol.connection_lost(exc)
    finally:
        if hasattr(self._sock, "shutdown") and self._sock.fileno() != -1:
            try:
                self._sock.shutdown(socket.SHUT_RDWR)
            except OSError:           # the peer has already reset the connection
                pass
        self._sock.close()
        self._sock = None
        server = self._server
        if server is not None:
            server._detach()
            self._server = None
        self._called_connection_lost = True


def patch_proactor():
    """Install the patch; a no-op outside Windows."""
    if sys.platform != "win32":
        return
    from asyncio import proactor_events
    proactor_events._ProactorBasePipeTransport._call_connection_lost = _call_connection_lost

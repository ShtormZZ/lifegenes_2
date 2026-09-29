"""winfix: a connection reset by the peer must not keep the server from shutting down."""
import sys

import pytest

from lifegenes import winfix


class _Sock:
    def __init__(self):
        self.closed = False

    def fileno(self):
        return -1 if self.closed else 3

    def shutdown(self, how):
        raise ConnectionResetError(10054, "reset by peer")

    def close(self):
        self.closed = True


class _Server:
    def __init__(self):
        self.detached = 0

    def _detach(self):
        self.detached += 1


class _Protocol:
    def __init__(self):
        self.lost = []

    def connection_lost(self, exc):
        self.lost.append(exc)


class _Transport:
    def __init__(self):
        self._called_connection_lost = False
        self._protocol = _Protocol()
        self._sock = sock = _Sock()
        self._server = server = _Server()
        self.sock, self.server = sock, server


def test_reset_connection_still_detaches_from_the_server():
    t = _Transport()
    winfix._call_connection_lost(t, None)
    assert t._protocol.lost == [None]
    assert t.sock.closed and t._sock is None
    assert t.server.detached == 1 and t._server is None
    assert t._called_connection_lost
    winfix._call_connection_lost(t, None)                # only once
    assert t.server.detached == 1


@pytest.mark.skipif(sys.platform != "win32", reason="the proactor loop is Windows-only")
def test_the_api_installs_the_patch():
    from asyncio import proactor_events

    import lifegenes.api  # noqa: F401
    assert proactor_events._ProactorBasePipeTransport._call_connection_lost is winfix._call_connection_lost

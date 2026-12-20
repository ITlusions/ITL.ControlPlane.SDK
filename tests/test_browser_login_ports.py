import socket
from http.server import BaseHTTPRequestHandler

import pytest

from itl_controlplane_sdk.auth import session


def _free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(('127.0.0.1', 0))
        return probe.getsockname()[1]


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return


def test_bind_uses_first_free_port_when_earlier_ports_are_busy():
    busy = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    busy.bind(('127.0.0.1', 0))
    busy.listen(1)
    free = _free_port()
    try:
        chosen, server = session._bind_callback_server(_Handler, (busy.getsockname()[1], free))
        server.server_close()
        assert chosen == free
    finally:
        busy.close()


def test_bind_raises_clear_error_when_every_port_is_busy():
    busy_sockets = []
    ports = []
    try:
        for _ in range(2):
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.bind(('127.0.0.1', 0))
            sock.listen(1)
            busy_sockets.append(sock)
            ports.append(sock.getsockname()[1])
        with pytest.raises(RuntimeError, match='free local callback port'):
            session._bind_callback_server(_Handler, tuple(ports))
    finally:
        for sock in busy_sockets:
            sock.close()


def test_default_port_list_matches_registered_redirect_uris():
    assert session.BROWSER_LOGIN_PORTS == (8765, 8766, 8767, 8768)

#!/usr/bin/env python3
"""Tiny HTTP file server for the short flows; forces the TCP congestion control
(accepted sockets inherit it from the listening socket on Linux)."""
import functools, http.server, socket, sys
host, port, root, cc = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4]
class S(http.server.ThreadingHTTPServer):
    def server_bind(self):
        self.socket.setsockopt(socket.IPPROTO_TCP, socket.TCP_CONGESTION, cc.encode())
        super().server_bind()
class H(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
S((host, port), functools.partial(H, directory=root)).serve_forever()

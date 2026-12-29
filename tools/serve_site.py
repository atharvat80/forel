"""Serve site/ on this computer. Browsers check for changes on every load."""

import functools
import http.server
import os
import sys


class Handler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()


class Server(http.server.ThreadingHTTPServer):
    # A page asks for more files at once than the usual five.
    request_queue_size = 64


port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
site = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "site")
print(f"http://127.0.0.1:{port}", flush=True)
try:
    Server(("127.0.0.1", port), functools.partial(Handler, directory=site)).serve_forever()
except KeyboardInterrupt:
    pass

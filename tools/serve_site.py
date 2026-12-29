"""Serve site/ on this computer. Files get a new address whenever one of them
changes, as they do when published, so a page never mixes old and new ones."""

import functools
import http.server
import io
import os
import sys


def stamp(folder):
    return format(max(entry.stat().st_mtime_ns for entry in os.scandir(folder) if entry.is_file()), "x")


class Handler(http.server.SimpleHTTPRequestHandler):
    def send_head(self):
        path = self.translate_path(self.path)
        if os.path.isdir(path):
            path = os.path.join(path, "index.html")
        if os.path.relpath(path, self.directory) not in ("index.html", "page.js"):
            return super().send_head()
        with open(path, "rb") as file:
            text = file.read().replace(b"?v=dev", b"?v=" + stamp(self.directory).encode())
        self.send_response(200)
        self.send_header("Content-Type", self.guess_type(path))
        self.send_header("Content-Length", str(len(text)))
        self.end_headers()
        return io.BytesIO(text)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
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

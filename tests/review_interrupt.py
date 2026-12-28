"""Interrupt a real Codex review, using only a stalled local mock Responses stream."""

import http.server
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

from host import Terminal


class Stream(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        if not self.path.endswith("/responses"):
            self.send_error(404)
            return
        self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        self.wfile.write(b'data: {"type":"response.created","response":{"id":"mock"}}\n\n')
        self.wfile.flush()
        started.set()
        finish.wait(15)


binary = str(Path(sys.argv[1]).resolve())
started, finish = threading.Event(), threading.Event()
with tempfile.TemporaryDirectory() as home, http.server.ThreadingHTTPServer(("127.0.0.1", 0), Stream) as server:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        os.chdir(home)
        Path("config.toml").write_text(
            'model="gpt-5.4"\nmodel_provider="fixture"\n'
            '[model_providers.fixture]\nname="Test provider"\nwire_api="responses"\n'
            f'base_url="http://127.0.0.1:{server.server_port}/v1"\n'
        )
        env = dict(os.environ, HOME=home, CODEX_HOME=home, FOREL_CONFIG=home + "/prefs.json")
        for key in ["OPENAI_API_KEY", "CODEX_API_KEY", "OPENAI_BASE_URL", "CODEX_APP_SERVER_URL"]:
            env.pop(key, None)
        with Terminal([binary], env, columns=108, rows=26) as t:
            t.idle(timeout=12)
            t.send("/review\r")
            t.see("Uncommitted changes")
            t.send("\x1b[B\r")
            t.see("Reviewing")
            end = time.monotonic() + 6
            while not started.is_set() and time.monotonic() < end:
                t.drain()
            assert started.is_set(), t.screen()
            t.send("\x1b")
            t.see("Interrupted.", timeout=5)
            t.idle(absent="Esc Stop")
            t.send("\x11")
        print("PASS  actual Codex review interrupted during a local mock stream")
    finally:
        finish.set()
        server.shutdown()

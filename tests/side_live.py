"""Temporary Codex home and a loopback Responses stream. No external model traffic."""

import http.server
import json
import os
import sys
import tempfile
import threading
import zipfile
from pathlib import Path

from host import Terminal


class Mock(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        if not self.path.endswith("/responses"):
            self.send_error(404)
            return
        body = self.rfile.read(int(self.headers["Content-Length"]))
        request = json.loads(body)
        calls.append(request)
        index = len(calls)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()

        def event(kind, **fields):
            self.wfile.write(b"data: " + json.dumps(dict(type=kind, **fields)).encode() + b"\n\n")
            self.wfile.flush()

        event("response.created", response={"id": f"r{index}"})
        if index == 2:
            active.set()
            release.wait(20)
        text = {
            1: "Context established",
            2: "Main reply received",
            3: "Side reply received",
            4: json.dumps({"summary": "Temporary recap reply", "next_action": "Check the archive"}),
        }[index]
        event(
            "response.output_item.done",
            item={
                "type": "message",
                "role": "assistant",
                "id": f"m{index}",
                "content": [{"type": "output_text", "text": text}],
            },
        )
        event("response.completed", response={"id": f"r{index}", "status": "completed", "output": []})


calls = []
active, release = threading.Event(), threading.Event()
binary = str(Path(sys.argv[1]).resolve())
with tempfile.TemporaryDirectory() as tmp, http.server.ThreadingHTTPServer(("127.0.0.1", 0), Mock) as server:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        os.chdir(tmp)
        Path("config.toml").write_text(
            'model="gpt-5.4"\nmodel_provider="fixture"\n'
            '[model_providers.fixture]\nname="Test provider"\nwire_api="responses"\n'
            f'base_url="http://127.0.0.1:{server.server_port}/v1"\n'
        )
        env = dict(os.environ, HOME=tmp, CODEX_HOME=tmp, FOREL_CONFIG=tmp + "/prefs.json")
        for k in ["OPENAI_API_KEY", "CODEX_API_KEY", "OPENAI_BASE_URL", "CODEX_APP_SERVER_URL"]:
            env.pop(k, None)
        with Terminal([binary], env, columns=143, rows=28) as t:
            t.idle(timeout=12)
            t.send("Keep this detail in context\r")
            t.see("Context established", timeout=10)
            t.idle()
            t.send("Parent request\r")
            t.see("Working")
            assert active.wait(7)
            t.send("/btw Independent question\r")
            t.see("Side reply received", timeout=10)
            assert len(calls) == 3
            items = json.dumps(calls[2]["input"])
            assert "Keep this detail in context" in items and "Context established" in items
            assert "Side conversation boundary." in items and "<side_conversation>" in items
            assert (
                items.index("Context established")
                < items.index("Side conversation boundary.")
                < items.index("Independent question")
            )
            # Leave a live parent parked with an independent temporary fork.
            t.send("\x18h")
            t.see("Parent request", absent="Side reply received")
            t.send("/new Parallel task\r")
            t.see("1 running", absent="Parent request")
            t.see("Thread renamed", timeout=8)
            t.send("draft for later")
            release.set()
            t.see("draft for later", absent="1 running")
            t.send("\x18t\r")
            t.see("Main reply received", absent="draft for later")
            t.see("Main reply received", absent="Side reply received")
            t.send("/side\r")
            t.see("Side reply received")
            t.send("\x18w")
            t.see("Close side chat?")
            t.send("\r")
            t.see("Side reply received", absent="Close side chat?")
            t.send("\x18w\x1b[B\r")
            t.see("Main reply received", absent="Side reply received")
            assert len(calls) == 3
            t.send("/recap\r")
            t.see("Temporary recap reply", timeout=12)
            t.see("Next: Check the archive", absent="Conversation recap")
            assert len(calls) == 4
            recap = json.dumps(calls[3]["input"])
            assert "Write a brief catch-up for a user returning" in recap and "Main reply received" in recap
            assert "Side reply received" not in recap
            assert calls[3]["text"]["format"]["schema"]["required"] == ["summary", "next_action"]
            assert not calls[3].get("tools"), [tool.get("name", tool.get("type")) for tool in calls[3]["tools"]]
            # Save only to the disposable HOME. This never selects Upload.
            t.send("/feedback\r\x1b[B\r")
            t.see("Diagnostics saved to", timeout=10)
            (archive,) = Path(tmp).glob("codex-feedback-*.zip")
            assert zipfile.is_zipfile(archive)
            t.send("/threads\r\r")
            t.see("draft for later", absent="Main reply received")
            t.send("\x11\x1b[B\r")
        print(
            "PASS  real Codex fork, concurrent thread switching, draft restore, tool-free recap and local diagnostics ZIP"
        )
    finally:
        release.set()
        server.shutdown()

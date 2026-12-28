"""Check task-only approval routing through the installed CLI and a loopback model."""

import http.server
import json
import os
import sys
import tempfile
import threading
from pathlib import Path

from host import Terminal


class Mock(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        if not self.path.endswith("/responses"):
            self.send_error(404)
            return
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        guardian = request.get("client_metadata", {}).get("x-openai-subagent") == "guardian"
        calls.append("review" if guardian else "main")
        index = calls.count("main")
        bodies.append(json.dumps(request.get("input")))
        if not guardian and index == 1:
            hold.wait(12)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()

        def event(kind, **fields):
            self.wfile.write(b"data: " + json.dumps(dict(type=kind, **fields)).encode() + b"\n\n")
            self.wfile.flush()

        rid = f"r{len(calls)}"
        event("response.created", response={"id": rid})
        if not guardian and index in (1, 2, 4):
            name = {1: "first", 2: "second", 4: "next-task"}[index]
            args = dict(
                cmd=f"echo {name}", sandbox_permissions="require_escalated", justification=f"Check the {name} approval"
            )
            item = dict(
                type="function_call",
                name="exec_command",
                id=f"fc{index}",
                call_id=f"command-{index}",
                arguments=json.dumps(args),
            )
        else:
            # Codex's reviewer declines the second command. The test answers the others.
            text = '{"outcome":"deny"}' if guardian else f"Task complete {index}"
            item = dict(type="message", role="assistant", id=f"m{rid}", content=[dict(type="output_text", text=text)])
        event("response.output_item.done", item=item)
        event("response.completed", response={"id": rid, "status": "completed", "output": []})


calls = []
bodies = []
hold = threading.Event()
binary = str(Path(sys.argv[1]).resolve())


def session(scenario):
    calls.clear()
    hold.clear()
    with tempfile.TemporaryDirectory() as tmp, http.server.ThreadingHTTPServer(("127.0.0.1", 0), Mock) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            os.chdir(tmp)
            Path("config.toml").write_text(
                'model="gpt-5.5"\nmodel_provider="fixture"\n'
                'approval_policy="on-request"\napprovals_reviewer="user"\nsandbox_mode="workspace-write"\n'
                "[features]\nguardian_approval=true\n"
                '[model_providers.fixture]\nname="Test provider"\nwire_api="responses"\n'
                f'base_url="http://127.0.0.1:{server.server_port}/v1"\n'
            )
            env = dict(os.environ, HOME=tmp, CODEX_HOME=tmp, FOREL_CONFIG=tmp + "/prefs.json")
            for k in ["OPENAI_API_KEY", "CODEX_API_KEY", "OPENAI_BASE_URL", "CODEX_APP_SERVER_URL"]:
                env.pop(k, None)
            with Terminal([binary], env, columns=104, rows=28) as t:
                t.idle(timeout=12)
                scenario(t)
                t.send("\x11")
        finally:
            server.shutdown()


def this_task(t):
    hold.set()
    t.send("First task\r")
    screen = t.see("Check the first approval", timeout=12)
    assert "echo first" in screen and "requestApproval" not in screen, screen
    t.answer("v")
    t.see("Approve for me")
    t.send("\x1b[A\r")
    screen = t.see("Codex reviews new steps")
    assert "echo first" in screen and calls == ["main"], screen
    t.answer("y")
    t.see("Task complete 3", timeout=12)
    t.idle()
    assert calls == ["main", "main", "review", "main"], calls
    t.send("Next task\r")
    t.see("Check the next-task approval", timeout=12)
    t.answer("n")
    t.see("Interrupted.", timeout=12)
    t.idle()
    assert calls.count("review") == 1, calls
    print("PASS  Codex reviews the second command only, then restores manual approval")


def preset(t):
    # Chosen while the task runs, so it has to reach that task as well.
    t.send("First task\r")
    t.see("Esc Stop")
    t.send("/approval\r")
    # The list opens on the preset in use.
    t.see("You approve, starting now")
    t.send("\x1b[A")
    t.see("Codex approves, starting now")
    t.send("\r")
    t.see("Approve for me is on")
    hold.set()
    # The step already underway keeps its reviewer.
    t.see("This one still needs you", timeout=12)
    t.answer("y")
    t.see("Task complete 3", timeout=12)
    t.idle()
    assert calls == ["main", "main", "review", "main"], calls
    t.send("Next task\r")
    t.see("Task complete 5", timeout=12)
    t.idle()
    assert calls.count("review") == 2, calls
    # A retry the user allows by hand is told to Codex with the next message.
    t.send("/approve\r")
    t.see("Refused by automatic review")
    t.see("1 / 2")
    t.send("\r")
    t.see("Approve one retry?")
    t.send("\x1b[B\r")
    t.see("You approved one retry of: ")
    assert "allowed" not in bodies[-1]
    t.send("Again\r")
    t.see("Task complete 6", timeout=12)
    assert "allowed" in bodies[-1] and "next-task" in bodies[-1].split("allowed")[0][-600:], bodies[-1][-1500:]
    print("PASS  a preset chosen during a task covers that task and the next")


for scenario in (this_task, preset):
    session(scenario)

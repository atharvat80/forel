"""Check turn handling and carried choices through the installed CLI and a loopback model."""

import http.server
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

from host import Terminal


class Mock(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if not self.path.endswith("/responses"):
            self.send_error(404)
            return
        server = self.server
        server.calls += 1
        n = server.calls
        server.models.append((request["model"], (request.get("reasoning") or {}).get("effort")))
        if server.failure == "refuse":
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b'{"error":{"message":"Mock refusal"}}')
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()

        def event(kind, **fields):
            self.wfile.write(b"data: " + json.dumps(dict(type=kind, **fields)).encode() + b"\n\n")
            self.wfile.flush()

        try:
            event("response.created", response={"id": f"r{n}"})
            if server.failure == "drop" and n <= 2:
                return
            # The first reply is quick. Later ones leave time to look and act.
            if n > 1:
                time.sleep(server.delay)
            if n == 2 and server.command:
                args = dict(
                    cmd="echo goal-step", sandbox_permissions="require_escalated", justification="Allow the goal step"
                )
                item = dict(
                    type="function_call",
                    name="exec_command",
                    id=f"fc{n}",
                    call_id=f"call-{n}",
                    arguments=json.dumps(args),
                )
            else:
                item = dict(
                    type="message",
                    role="assistant",
                    id=f"m{n}",
                    content=[dict(type="output_text", text=f"Reply {n} done")],
                )
            event("response.output_item.done", item=item)
            event(
                "response.completed",
                response={
                    "id": f"r{n}",
                    "status": "completed",
                    "output": [],
                    "usage": dict(
                        input_tokens=100,
                        input_tokens_details=None,
                        output_tokens=5,
                        output_tokens_details=None,
                        total_tokens=105,
                    ),
                },
            )
        except (BrokenPipeError, ConnectionResetError):
            pass  # Codex closes the stream when a turn is interrupted.


def session(script, delay=0, command=False, failure="", config=""):
    with (
        tempfile.TemporaryDirectory(prefix="forel-turns-") as tmp,
        http.server.ThreadingHTTPServer(("127.0.0.1", 0), Mock) as server,
    ):
        server.calls, server.delay, server.command = 0, delay, command
        server.failure, server.models = failure, []
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            Path(tmp, "config.toml").write_text(
                'model="gpt-5.5"\nmodel_provider="fixture"\n'
                'approval_policy="on-request"\napprovals_reviewer="user"\nsandbox_mode="workspace-write"\n'
                + config
                + '[model_providers.fixture]\nname="Test provider"\nwire_api="responses"\n'
                f'base_url="http://127.0.0.1:{server.server_port}/v1"\n'
            )
            env = dict(os.environ, HOME=tmp, CODEX_HOME=tmp, FOREL_CONFIG=tmp + "/prefs.json")
            for key in ["OPENAI_API_KEY", "CODEX_API_KEY", "OPENAI_BASE_URL", "CODEX_APP_SERVER_URL"]:
                env.pop(key, None)
            script(server, env, tmp)
        finally:
            server.shutdown()


def start(env, *args):
    return Terminal([binary, *args], env, columns=120, rows=30)


def hello(t):
    t.idle(timeout=12)
    t.send("hello\r")
    t.see("Reply 1 done", timeout=12)
    t.idle(timeout=12)


def quiet(t, server, seconds=2.5):
    """No model call may start once a goal is stopped."""
    before = server.calls
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        t.drain()
    assert server.calls == before, f"{server.calls - before} model calls after Stop\n{t.screen()}"


def goal(server, env, tmp):
    with start(env) as t:
        hello(t)
        t.send("/goal Finish the work\r")
        screen = t.see("Allow the goal step", timeout=12)
        assert "echo goal-step" in screen and "Unsupported request" not in screen, screen
        t.answer("y")
        t.see("Reply 3 done", timeout=15)
        # The goal continues in another turn, which shows as working and stops.
        t.see("Esc Stop", timeout=12)
        t.send("\x1b")
        t.see("Interrupted.", timeout=12)
        t.see("Goal paused", timeout=12)
        t.idle(timeout=12)
        quiet(t, server)
        t.send("\x11")


def resume(server, env, tmp):
    with start(env) as t:
        hello(t)
        t.send("/goal Finish the work\r")
        t.see("Esc Stop", timeout=12)
        t.send("\x11")
        t.see("Quit workspace?")
        t.send("\x1b[B\r")
        end = time.monotonic() + 3
        while t.process.poll() is None and time.monotonic() < end:
            t.drain()
    thread = next(Path(tmp, "sessions").rglob("*.jsonl")).stem[-36:]
    with start(env, "resume", thread) as t:
        screen = t.see("Esc Stop", timeout=15)
        assert "hydration" not in screen, screen
        t.send("\x1b")
        t.see("Goal paused", timeout=12)
        t.idle(timeout=12)
        quiet(t, server)
        t.send("\x11")


def compact(server, env, tmp):
    with start(env) as t:
        hello(t)
        t.send("/compact\r")
        t.see("Compacting context", timeout=6)
        t.see("Esc Stop")
        t.send("next message\r")
        screen = t.see("Compacting  Tab to queue")
        assert "NotSteerable" not in screen, screen
        t.send("\t")
        t.see("Context compacted", timeout=15)
        # The queued message is delivered once compaction ends.
        t.see("Reply 3 done", timeout=15)
        t.idle(timeout=12)
        t.send("\x11")


def decline(server, env, tmp):
    with start(env) as t:
        hello(t)
        t.send("run it\r")
        t.see("Decline", timeout=12)
        t.answer("n")
        t.see("Interrupted.", timeout=12)
        t.idle(timeout=12)
        quiet(t, server)
        t.send("\x11")


def choices(server, env, tmp):
    with start(env) as t:
        hello(t)
        t.send("/model gpt-5.6-sol\r")
        t.see("gpt-5.6-sol")
        # The levels come from the catalog the first time the menu opens.
        t.send("/effort\r")
        t.see("Ultra", timeout=12)
        t.send("high\r")
        t.see("gpt-5.6-sol high")
        t.send("/effort\r")
        t.see("› High")
        t.send("\x1b")
        t.see("Ask Codex", absent="Choose")
        t.send("/permissions :read-only\r")
        t.see("Permission profile  :read-only", timeout=12)
        for n in (2, 3):
            t.send("/new\r")
            t.see("Ask Codex", absent=f"Reply {n - 1} done", timeout=12)
            t.idle(timeout=12)
            t.send("again\r")
            t.see(f"Reply {n} done", timeout=12)
            t.idle(timeout=12)
        t.send("\x11")
    assert server.models[1:] == [("gpt-5.6-sol", "high")] * 2, server.models
    used = {}
    for path in Path(tmp, "sessions").rglob("*.jsonl"):
        for line in path.read_text().splitlines():
            record = json.loads(line)
            if record.get("type") == "turn_context":
                used.setdefault(path, []).append(record["payload"]["sandbox_policy"]["type"])
    assert sorted(used.values()) == [["read-only"], ["read-only"], ["workspace-write"]], used


def failure(server, env, tmp):
    with start(env) as t:
        t.idle(timeout=12)
        t.send("hello\r")
        t.see("Mock refusal", timeout=12)
        t.idle(timeout=12)
        assert t.screen().count("Mock refusal") == 1, t.screen()
        t.send("\x11")


def retry(server, env, tmp):
    with start(env) as t:
        t.idle(timeout=12)
        t.send("hello\r")
        t.see("Reconnecting...", timeout=12)
        t.see("Reply 3 done", timeout=20)
        t.idle(timeout=12)
        assert "Reconnecting" not in t.screen(), t.screen()
        t.send("\x11")


def warning(server, env, tmp):
    with start(env) as t:
        t.idle(timeout=12)
        t.see("Under-development features enabled", timeout=6)
        t.send("\x11")


CASES = dict(
    decline=(lambda: session(decline, command=True), "declining a command stops the turn"),
    choices=(lambda: session(choices), "/new keeps the chosen model, reasoning and permissions"),
    failure=(lambda: session(failure, failure="refuse"), "a failure is shown once"),
    retry=(lambda: session(retry, failure="drop"), "retries do not stay in the transcript"),
    warning=(lambda: session(warning, config="[features]\nmulti_env_copy_file=true\n"), "Codex warnings are shown"),
    goal=(lambda: session(goal, 1, command=True), "a goal turn is visible, asks for approval and stops"),
    resume=(lambda: session(resume, 2), "a resumed goal is visible and stops"),
    compact=(lambda: session(compact, 2), "compaction is visible and holds messages"),
)

if __name__ == "__main__":
    binary = str(Path(sys.argv[1]).resolve())
    for name in sys.argv[2:] or CASES:
        run, label = CASES[name]
        run()
        print(f"PASS  {label}", flush=True)

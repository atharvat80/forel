"""Approve and decline a subagent's command through the installed CLI and a loopback model."""

import http.server
import json
import os
import sys
import tempfile
import threading
from pathlib import Path

from host import Terminal


def handler(calls, version, replies, answer):
    class Mock(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            if not self.path.endswith("/responses"):
                self.send_error(404)
                return
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            text = json.dumps(request["input"])
            # Each child gets its own marker. The parent is the only caller that
            # has the user's words without having been handed a child task last.
            child = "CHILDTASK" in text and "spawn-1" not in text
            guardian = request.get("client_metadata", {}).get("x-openai-subagent") == "guardian"
            child = child and not guardian
            calls.append("guardian" if guardian else "child" if child else "root")
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()

            def event(kind, **fields):
                self.wfile.write(b"data: " + json.dumps(dict(type=kind, **fields)).encode() + b"\n\n")
                self.wfile.flush()

            n = len(calls)
            event("response.created", response={"id": f"r{n}"})
            if guardian:
                item = dict(
                    type="message",
                    role="assistant",
                    id=f"m{n}",
                    content=[dict(type="output_text", text='{"outcome":"allow"}')],
                )
            elif child and answer == "switch" and "child-cmd" in text and "child-two" not in text:
                item = dict(
                    type="function_call",
                    name="exec_command",
                    id="fc3",
                    call_id="child-two",
                    arguments=json.dumps(
                        dict(
                            cmd="echo from-second",
                            sandbox_permissions="require_escalated",
                            justification="Check the second approval",
                        )
                    ),
                )
            elif child and "child-cmd" not in text:
                item = dict(
                    type="function_call",
                    name="exec_command",
                    id="fc2",
                    call_id="child-cmd",
                    arguments=json.dumps(
                        dict(
                            cmd="echo from-child",
                            sandbox_permissions="require_escalated",
                            justification="Check the child approval",
                        )
                    ),
                )
            elif not child and "spawn-1" not in text:
                args = dict(message="CHILDTASK run echo")
                if version == "v2":
                    args.update(task_name="scout", fork_turns="none")
                item = dict(
                    type="function_call",
                    name="spawn_agent",
                    id="fc1",
                    call_id="spawn-1",
                    namespace="collaboration" if version == "v2" else "multi_agent_v1",
                    arguments=json.dumps(args),
                )
            else:
                said = "The parent turn is over"
                if child:
                    said = (
                        "Child ran it"
                        if "from-child\\\\n" in text or "exited with code 0" in text
                        else "Child was refused"
                    )
                    replies.append(said)
                item = dict(type="message", role="assistant", id=f"m{n}", content=[dict(type="output_text", text=said)])
            event("response.output_item.done", item=item)
            event("response.completed", response={"id": f"r{n}", "status": "completed", "output": []})

    return Mock


def reopen(binary, version, env, tmp):
    """The saved conversation only says that the agent started. Its own last turn says it stopped."""
    saved = [json.loads(f.read_text().splitlines()[0])["payload"] for f in Path(tmp).rglob("rollout*.jsonl")]
    root = next(meta["id"] for meta in saved if not meta.get("parent_thread_id"))
    with Terminal([binary, "resume", root], env, columns=150, rows=36) as t:
        t.see("ROOTTASK delegate", timeout=6)
        t.send("/agents\r")
        # The tree opens on the agent, and Enter shows what it did.
        t.see("m Message", timeout=6)
        screen = t.see("Main  1 agent", absent="still working", timeout=6)
        assert "Stopped" in screen, screen
        t.send("\r")
        t.see("‹ Main ›", timeout=6)
        # v1 prompts are readable. Codex encrypts the newer ones.
        screen = t.see(
            "CHILDTASK run echo" if version == "v1" else "Codex encrypts what it tells this agent", timeout=6
        )
        assert "Stopped" in screen and "/bin/zsh" not in screen, screen
        if version == "v2":
            assert "scout" in screen, screen
        if "SHOW" in os.environ:
            print(screen)
        t.send("\x1b")
        t.see("m Message", absent="‹ Main")
        t.send("\x1b")
        t.idle()
        t.send("\x11")


def exercise(binary, version, answer):
    calls, replies = [], []
    with (
        tempfile.TemporaryDirectory() as tmp,
        http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler(calls, version, replies, answer)) as server,
    ):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            Path(tmp, "config.toml").write_text(
                'model="gpt-5.5"\nmodel_provider="fixture"\n'
                'approval_policy="on-request"\napprovals_reviewer="user"\nsandbox_mode="workspace-write"\n'
                f"[features]\nguardian_approval=true\nmulti_agent_v2={'true' if version == 'v2' else 'false'}\n"
                '[model_providers.fixture]\nname="Test provider"\nwire_api="responses"\n'
                f'base_url="http://127.0.0.1:{server.server_port}/v1"\n'
            )
            env = dict(os.environ, HOME=tmp, CODEX_HOME=tmp, FOREL_CONFIG=tmp + "/prefs.json")
            for k in ["OPENAI_API_KEY", "CODEX_API_KEY", "OPENAI_BASE_URL", "CODEX_APP_SERVER_URL"]:
                env.pop(k, None)
            with Terminal([binary], env, columns=150, rows=36) as t:
                t.idle(timeout=6)
                t.send("ROOTTASK delegate\r")
                screen = t.see("Check the child approval", timeout=6)
                assert "echo from-child" in screen and "Unsupported" not in screen, screen
                if answer == "reopen":
                    # Leave with the agent still at work, so it never finishes.
                    t.send("\x11")
                    t.see("Quit workspace?")
                    t.send("\x1b[B\r")
                elif answer == "switch":
                    # The agent started with the old reviewer. Only the older
                    # runtime lets anyone but the parent change that.
                    t.answer("v")
                    t.see("Approve for me")
                    t.send("\x1b[A\r")
                    t.see("This one still needs you" if version == "v1" else "will still ask you")
                    t.answer("y")
                    if version == "v2":
                        t.see("Check the second approval", timeout=6)
                        t.answer("y")
                    t.see("Child ran it", timeout=6)
                    assert calls.count("guardian") == (1 if version == "v1" else 0), calls
                    t.idle()
                    t.send("\x11")
                else:
                    # The parent may already be idle. The request must remain.
                    t.answer(answer)
                    # Declining stops the agent, so it makes no further model call.
                    screen = t.see("Child ran it" if answer == "y" else "Stopped", timeout=6)
                    assert "No permission granted" not in screen, screen
                    assert replies == (["Child ran it"] if answer == "y" else []), (replies, screen)
                    t.idle()
                    t.send("\x11")
            if answer == "reopen":
                reopen(binary, version, env, tmp)
        finally:
            server.shutdown()


if __name__ == "__main__":
    binary = str(Path(sys.argv[1]).resolve())
    failures = []

    def attempt(version, answer):
        try:
            exercise(binary, version, answer)
        except BaseException as problem:  # noqa: BLE001 - reported below, with the other threads
            failures.append(f"{version} {answer}: {problem}")

    threads = [
        threading.Thread(target=attempt, args=case)
        for case in [
            ("v1", "y"),
            ("v1", "n"),
            ("v2", "y"),
            ("v1", "switch"),
            ("v2", "switch"),
            ("v1", "reopen"),
            ("v2", "reopen"),
        ]
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    if failures:
        sys.exit("\n\n".join(failures))
    print("PASS  subagent approvals reach the user and return to the agent, for both agent runtimes")
    print("PASS  a new reviewer reaches a running agent, or its card says that Codex refused")
    print("PASS  a reopened conversation shows an interrupted agent as stopped, with its prompt or why it is hidden")

"""Shell commands and rewind through the installed CLI and a loopback model."""

import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from host import Terminal


def handler(calls):
    class Mock(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            if not self.path.endswith("/responses"):
                self.send_error(404)
                return
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            text = json.dumps(request["input"])
            seen = [w for w in ("ALPHA", "BRAVO", "CHARLIE", "SHELL-42") if w in text]
            calls.append(
                dict(
                    seen=seen, text=text, model=request["model"], effort=(request.get("reasoning") or {}).get("effort")
                )
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()

            def event(kind, **fields):
                self.wfile.write(b"data: " + json.dumps(dict(type=kind, **fields)).encode() + b"\n\n")
                self.wfile.flush()

            n = len(calls)
            event("response.created", response={"id": f"r{n}"})
            event(
                "response.output_item.done",
                item=dict(
                    type="message",
                    role="assistant",
                    id=f"m{n}",
                    content=[dict(type="output_text", text=f"Reply {n} done")],
                ),
            )
            event("response.completed", response={"id": f"r{n}", "status": "completed", "output": []})

    return Mock


def move(t, home, calls):
    """The conversation goes on in a folder that nobody has decided about yet."""
    far = home / "far"
    far.mkdir()
    subprocess.run(["git", "init", "-q", str(far)], check=True)
    config = home / "config.toml"
    # Write access here is what makes Codex trust a folder without asking.
    config.write_text(config.read_text().replace("read-only", "workspace-write"))
    for answer in ("\r", "\x1b[B\r"):
        assert "trust_level" not in config.read_text()
        t.send(f"/cd {far}\r")
        t.see("Trust this folder?", timeout=8)
        t.send(answer)
        t.see("Reply 4 done", absent="Trust this folder?", timeout=8)
        t.idle(timeout=8)
    t.see("Working in far now")
    assert f'[projects."{far}"]\ntrust_level = "trusted"' in config.read_text(), config.read_text()
    n = len(calls)
    t.send("CHARLIE please\r")
    t.see(f"Reply {n + 1} done", timeout=8)
    t.idle(timeout=8)
    assert calls[n]["seen"] == ["ALPHA", "BRAVO", "CHARLIE"], calls[n]
    # It keeps the access it had, although new threads would now get more.
    told = calls[n]["text"]
    assert "read-only" in told and "workspace-write" not in told, told[-3000:]
    assert f"<cwd>{far}</cwd>" in calls[n]["text"], calls[n]["text"][-1500:]


def pick_default(t, home):
    """The picked model is what the next Codex starts with."""
    config = home / "config.toml"
    before = config.read_text()
    t.send("/model\r")
    t.see("Model    ", timeout=8)
    t.idle(timeout=8)
    t.send("\x1b[A\r")
    t.see("Reasoning level", timeout=8)
    t.see("Save as default")
    t.send("\r")
    t.see("saved as default", timeout=8)
    top = config.read_text().split("[")[0]
    old = before.split("[")[0]
    assert (
        top != old
        and "model_reasoning_effort" in top
        and sum(x.split("=")[0].strip() == "model" for x in top.splitlines()) == 1
    ), top
    assert config.read_text().split("[", 1)[1] == before.split("[", 1)[1]


def shop(far):
    """A marketplace in the repository, with one plugin that has a skill."""
    plugin = far / "plugins/greeter"
    for folder in (far / ".agents/plugins", plugin / ".codex-plugin", plugin / "skills/hello"):
        folder.mkdir(parents=True)
    (plugin / ".codex-plugin/plugin.json").write_text(
        json.dumps(dict(name="greeter", version="1.0.0", description="Says hello"))
    )
    (plugin / "skills/hello/SKILL.md").write_text("---\nname: hello\ndescription: Say hello\n---\nHi")
    (far / ".agents/plugins/marketplace.json").write_text(
        json.dumps(
            dict(
                name="local-shop",
                plugins=[
                    dict(
                        name="greeter",
                        source=dict(source="local", path="./plugins/greeter"),
                        policy=dict(installation="AVAILABLE", authentication="ON_INSTALL"),
                        category="Tools",
                    )
                ],
            )
        )
    )


def plugins(t, config):
    def act(keys, done):
        t.send("/plugins\r")
        t.see("greeter", timeout=8)
        t.send("greeter\r")
        t.see("Skills: greeter:hello", timeout=8)
        t.send("\r")
        t.see("Change this plugin?")
        t.send(keys + "\r")
        t.see(done, timeout=8)
        t.idle(timeout=8)

    name = '[plugins."greeter@local-shop"]\nenabled = '
    act("\x1b[B", "greeter is installed")
    assert name + "true" in config.read_text(), config.read_text()
    act("\x1b[B", "greeter turned off")
    assert name + "false" in config.read_text(), config.read_text()
    act("\x1b[B\x1b[B", "greeter removed")
    assert "greeter" not in config.read_text(), config.read_text()


def hooks(t, home, calls):
    """A new hook does not run before it is trusted, and does right after."""
    proof = home / "hook-ran"
    with open(home / "config.toml", "a") as f:
        f.write(
            f'\n[[hooks.UserPromptSubmit]]\n[[hooks.UserPromptSubmit.hooks]]\ntype = "command"\ncommand = "touch {proof}"\n'
        )

    def talk():
        n = len(calls)
        t.send("ALPHA please\r")
        t.see(f"Reply {n + 1} done", timeout=8)
        t.idle(timeout=8)

    with t:
        talk()
        assert not proof.exists()
        t.send("/hooks\r")
        t.see("New, needs review", timeout=8)
        t.send("\r")
        t.see("hook-ran")
        t.see("Trust this hook")
        t.send("\x1b[B\r")
        t.see("On   touch", timeout=8)
        t.send("\x1b")
        t.idle(timeout=8)
        talk()
        assert proof.exists()
        t.send("\x11")


def keymap(t, config):
    """A key changed here is in Codex's settings, and Codex gives it back."""

    def change(keys, done):
        t.send("/keymap\r")
        t.see("Change keys", timeout=8)
        t.send("Earlier\r")
        t.see("Now   ")
        for key, answer in keys:
            t.send(key)
            t.see(answer, timeout=8)
        t.see(done, timeout=8)
        t.idle(timeout=8)

    change((("\r", "Use Ctrl or Alt"), ("\x1b[21~", "Earlier messages: F10")), "Ctrl-P commands")
    assert 'history_search_previous = ["f10"]' in config.read_text(), config.read_text()
    change((("\x1b[B" * 3, "Back to the usual key"), ("\r", "Earlier messages: usual key")), "Ctrl-P commands")
    assert "history_search_previous" not in config.read_text(), config.read_text()


def remove(t, sessions):
    before = set(sessions.rglob("*.jsonl"))
    t.send("/delete\r")
    t.see("Delete this conversation?")
    t.send("\x1b[B\r")
    t.see("Conversation deleted", absent="ALPHA please\n", timeout=8)
    t.idle(timeout=8)
    left = set(sessions.rglob("*.jsonl"))
    # The conversation it was copied from by /cd is another one, and stays.
    assert left < before and len(before) - len(left) == 1 and left, (before, left)


def exercise(binary):
    calls = []
    with (
        tempfile.TemporaryDirectory() as tmp,
        http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler(calls)) as server,
    ):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            Path(tmp, "config.toml").write_text(
                'model="gpt-5.5"\nmodel_provider="fixture"\n'
                'approval_policy="on-request"\nsandbox_mode="read-only"\n'
                '[model_providers.fixture]\nname="Test provider"\nwire_api="responses"\n'
                f'base_url="http://127.0.0.1:{server.server_port}/v1"\n'
            )
            env = dict(os.environ, HOME=tmp, CODEX_HOME=tmp, FOREL_CONFIG=tmp + "/prefs.json")
            # The mock numbers replies by request. Only count conversation turns.
            Path(env["FOREL_CONFIG"]).write_text(json.dumps(dict(version=3, values=["names=Off"])))
            for k in ["OPENAI_API_KEY", "CODEX_API_KEY", "OPENAI_BASE_URL", "CODEX_APP_SERVER_URL"]:
                env.pop(k, None)
            with Terminal([binary], env, columns=120, rows=36) as t:
                t.idle(timeout=8)
                for i, word in enumerate(("ALPHA", "BRAVO"), 1):
                    t.send(f"{word} please\r")
                    t.see(f"Reply {i} done", timeout=8)
                    t.idle(timeout=8)
                # The sandbox is read-only, so writing proves where this ran.
                proof = Path(tmp, "proof")
                # Typed, because a command that arrives whole counts as a paste.
                t.send("!")
                t.see("outside the sandbox")
                t.send(f"echo SHELL-$((40+2)); touch {proof}")
                t.see("outside the sandbox")
                t.send("\r")
                t.see("SHELL-42", timeout=8)
                t.idle(timeout=8)
                assert proof.exists() and len(calls) == 2, calls
                t.send("CHARLIE please\r")
                t.see("Reply 3 done", timeout=8)
                t.idle(timeout=8)
                assert calls[2]["seen"] == ["ALPHA", "BRAVO", "CHARLIE", "SHELL-42"], calls
                # Go back to BRAVO. Nothing after ALPHA may reach the model again.
                t.send("\x1b")
                t.see("Esc again")
                t.send("\x1b")
                t.see("Edit an earlier message")
                t.send("BRAVO\r")
                t.see("Rewind conversation?")
                t.send("\x1b[B\r")
                screen = t.see("Files are unchanged", timeout=8)
                assert "Reply 2" not in screen and "SHELL-42" not in screen and "BRAVO please" in screen, screen
                assert proof.exists()
                t.send("\x1b.")
                t.see("from the next turn", timeout=8)
                t.send(" again\r")
                t.see("Reply 4 done", timeout=8)
                t.idle(timeout=8)
                assert calls[3]["seen"] == ["ALPHA", "BRAVO"], calls
                assert calls[3]["effort"] != calls[2]["effort"], calls
                # A rewound thread has a second file. Both names hold its ID.
                names = [f.stem for f in Path(tmp, "sessions").rglob("*.jsonl")]
                ids = {name[len("rollout-2026-01-01T00-00-00-") :][:36] for name in names}
                assert len(names) == 2 and len(ids) == 1, names
                thread = ids.pop()
                t.send("\x11")
            # The shorter conversation is what Codex saved.
            with Terminal([binary, "resume", thread], env, columns=120, rows=36) as t:
                screen = t.see("Reply 4 done", timeout=8)
                assert "Reply 1 done" in screen and "Reply 2" not in screen and "Reply 3" not in screen, screen
                t.idle(timeout=8)
                t.send("\x1b[A")
                t.see("BRAVO please again")
                t.send("\x03")
                move(t, Path(tmp).resolve(), calls)
                pick_default(t, Path(tmp))
                remove(t, Path(tmp, "sessions"))
                t.send("\x11")
            # Everything on the command line reaches the model in the first request.
            n = len(calls)
            shop(Path(tmp, "far"))
            with Terminal(
                [binary, "-m", "gpt-5.5", "-C", str(Path(tmp, "far")), "CHARLIE please"], env, columns=120, rows=36
            ) as t:
                t.see(f"Reply {n + 1} done", timeout=8)
                t.idle(timeout=8)
                plugins(t, Path(tmp, "config.toml"))
                keymap(t, Path(tmp, "config.toml"))
                t.send("\x11")
            assert calls[n]["model"] == "gpt-5.5" and calls[n]["seen"] == ["CHARLIE"], calls[n]
            hooks(Terminal([binary], env, columns=120, rows=36), Path(tmp).resolve(), calls)
            assert f"<cwd>{Path(tmp).resolve() / 'far'}</cwd>" in calls[n]["text"], calls[n]["text"][-1500:]
        finally:
            server.shutdown()


if __name__ == "__main__":
    exercise(str(Path(sys.argv[1]).resolve()))
    print("PASS  shell commands, rewind and reasoning steps through the installed Codex")

#!/usr/bin/env python3
"""Scripted Codex peer and interactive multi-thread tests."""

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path


def peer():
    def send(**obj):
        print(json.dumps(obj), flush=True)

    def read():
        line = sys.stdin.readline()
        if not line:
            sys.exit(0)
        with open(os.environ["TRANSCRIPT"], "a") as trace:
            trace.write(line)
        return json.loads(line)

    def event(thread, method, **params):
        send(method=method, params=dict(threadId=thread, turnId="same", **params))

    def finish(thread):
        event(thread, "turn/completed", turn=dict(id="same", status="completed"))

    def message(thread, text):
        event(thread, "item/agentMessage/delta", itemId="reply", delta=text)

    start = dict(
        cwd="/tmp",
        model="fixture",
        modelProvider="provider",
        approvalPolicy="on-request",
        approvalsReviewer="user",
        activePermissionProfile={"id": "basic"},
        runtimeWorkspaceRoots=["/tmp"],
        sandbox={"type": "workspaceWrite"},
    )
    history = [
        dict(
            id="original",
            startedAt=1704067200,
            items=[
                {"type": "userMessage", "id": "u", "content": [{"type": "text", "text": "Original request"}]},
                {"type": "agentMessage", "id": "a", "text": "Parent history", "startedAtMs": 1704074520000},
            ],
        )
    ]
    send(id=read()["id"], result={})
    assert read()["method"] == "initialized"
    folder = read()
    assert folder["method"] == "config/read"
    projects = {folder["params"]["cwd"]: dict(trust_level="trusted")}
    send(id=folder["id"], result=dict(config=dict(projects=projects)))
    send(id=read()["id"], result=dict(start, thread=dict(id="main", turns=history)))
    forks = 0
    injected = set()
    while True:
        req = read()
        rid, method = req["id"], req.get("method")
        if not method:
            assert rid == "side-1-3" and req["result"]["decision"] == "decline"
            message("main", "Parent declined")
            finish("main")
            continue
        p = req["params"]
        if method in ("thread/list", "model/list", "config/read"):
            send(id=rid, result={"data": []})
            continue
        thread = p["threadId"]
        if method == "thread/fork":
            forks += 1
            assert thread == "main" and p["ephemeral"] and p["excludeTurns"]
            assert p["modelProvider"] == "provider" and p["model"] == "fixture"
            assert p["permissions"] == "basic" and p["approvalPolicy"] == "on-request"
            if forks == 3:
                send(id=rid, error={"message": "Cannot fork here"})
                continue
            info = dict(start, thread=dict(id=f"child{forks}", ephemeral=True, turns=history))
            if forks == 4:
                info["sandbox"] = {"type": "dangerFullAccess"}
            send(id=rid, result=info)
        elif method == "thread/inject_items":
            assert thread.startswith("child")
            assert [v["role"] for v in p["items"]] == ["developer", "user"]
            assert "Side conversation boundary." in str(p["items"])
            if thread == "child5":
                send(id=rid, error={"message": "Injection refused"})
                continue
            if thread == "child6":
                send(id=rid, result=None)
                continue
            injected.add(thread)
            send(id=rid, result={})
        elif method == "turn/start":
            assert thread == "main" or thread in injected
            text = p["input"][0]["text"]
            send(id=rid, result={"turn": {"id": "same"}})
            if text == "hold":
                message(thread, "Main in progress")
            elif text == "one":
                message(thread, "First child response")
            elif text == "second":
                message(thread, "Second child response")
                finish(thread)
                # A server-initiated approval can reuse an outgoing request ID.
                send(
                    method="item/commandExecution/requestApproval",
                    id="side-1-3",
                    params=dict(threadId="main", turnId="same", itemId="req", command="echo main-only"),
                )
            else:
                message(thread, "Reply for " + text)
                finish(thread)
        elif method == "turn/interrupt":
            assert thread == "child1"
            send(id=rid, result={})
            event(thread, "turn/completed", turn=dict(id="same", status="interrupted"))
        elif method == "thread/unsubscribe":
            assert thread.startswith("child")
            send(id=rid, result={"status": "unsubscribed"})
            message(thread, "Stale side event")
        else:
            raise AssertionError(req)


def exercise(binary):
    from host import Terminal

    with tempfile.TemporaryDirectory() as home:
        codex = Path(home, "codex")
        shutil.copyfile(__file__, codex)
        codex.chmod(0o700)
        trace = Path(home, "calls")
        Path(home, "prefs").write_text(json.dumps(dict(version=2, values=["select=Off"])))
        env = dict(
            os.environ,
            PATH=home + os.pathsep + os.environ["PATH"],
            CODEX_HOME=home,
            FOREL_CONFIG=home + "/prefs",
            TRANSCRIPT=str(trace),
            TZ="UTC",
        )

        def records(method):
            return [r["params"] for r in map(json.loads, trace.read_text().splitlines()) if r.get("method") == method]

        with Terminal([binary], env, columns=144, rows=30) as t:
            t.see("1 Jan 00:00")
            t.see("1 Jan 02:02")
            t.send("hold\r")
            t.see("Main in progress")
            t.send("/btw one\r")
            wide = t.see("First child response")
            assert "Main in progress" in wide and wide.count("Parent history") == 1
            assert len(records("turn/start")) == 2
            t.send("child draft")
            screen = t.see("child draft").splitlines()
            y = next(i for i, row in enumerate(screen) if "child draft" in row)
            x = screen[y].index("child draft")
            t.send(f"\x1b[<0;{x + 5};{y + 1}M\x1b[<32;{x + 1};{y + 1}M\x1b[<0;{x + 1};{y + 1}m")
            t.send("\x1b[200~side\x1b[201~")
            t.see("side draft")
            t.send("\x1a\x05")
            t.see("child draft")
            t.send("\x1fmain draft")
            t.see("main draft")
            t.resize(99, 26)
            t.see("main draft", absent="child draft")
            t.send("\x1f")
            t.see("child draft", absent="main draft")
            # The workspace-level confirmation must restore keyboard focus to
            # this side chat even when Enter and more text arrive together.
            t.send("\x11")
            t.see("Quit workspace?")
            t.see("2 drafts")
            t.send("\r!")
            t.see("child draft!", absent="main draft")
            assert len(records("turn/start")) == 2
            t.send("\x7f")
            t.see("child draft", absent="child draft!")
            t.resize(100, 26)
            t.see("main draft")
            t.see("child draft")
            t.resize(144, 30)
            wide = t.until(lambda s: "main draft" in s and "child draft" in s and "│" in s.splitlines()[0])
            divider = wide.splitlines()[0].rindex("│")
            t.send(f"\x1b[<0;{divider + 1};6M\x1b[<32;84;6M\x1b[<0;84;6m")
            t.until(lambda s: s.splitlines()[0].rfind("│") < divider)
            t.send("\x15\x03")
            t.see("Interrupted.")
            assert records("turn/interrupt") == [{"threadId": "child1", "turnId": "same"}]
            t.send("\x18h")
            t.see("main draft", absent="First child response")
            t.send("\x15/side\r")
            t.see("First child response")
            assert len(records("thread/fork")) == 1
            t.send("\x1f/side second\r")
            t.see("Second child response")
            t.see("Main needs input")
            t.send("y")
            t.see("› y")
            t.send("\x1f")
            t.see("echo main-only")
            t.answer("n")
            t.see("Parent declined")
            t.send("\x18s")
            t.see("Side chats")
            t.send("\r")
            t.see("First child response")
            t.send("\x18w")
            title = lambda s: next((line for line in s.splitlines() if "Close side chat?" in line), "")
            modal = t.until(lambda s: "✕" in title(s)).splitlines()
            assert modal[0].count("│") == wide.splitlines()[0].count("│")
            # The dialog straddles main and side, with its origin in the terminal.
            y = next(i for i, line in enumerate(modal) if "Close side chat?" in line)
            t.click(modal[y].index("✕"), y)
            t.see("First child response", absent="Close side chat?")
            t.send("\x18w")
            t.see("Close side chat?")
            t.send("\r")
            t.see("First child response", absent="Close side chat?")
            t.send("\x18w\x1b[B\r")
            t.see("Parent declined", absent="First child response")
            t.send("/btw\r")
            t.see("Second child response")
            t.send("\x15/clean\r")
            t.see("Available in the main")
            t.send("\x15/archive\r")
            t.see("Close side chat?")
            t.send("\x1b[B\r")
            t.see("Parent declined", absent="Second child response")
            assert not records("thread/archive") and not records("thread/backgroundTerminals/clean")
            for question, failure in [
                ("retry", "Cannot fork here"),
                ("mismatch", "permissions differ"),
                ("boundary", "Injection refused"),
                ("malformed", "Unexpected side chat response"),
            ]:
                t.send(f"/side {question}\r")
                t.see(failure)
                result = t.see("/side " + question)
                assert failure in result, result
                t.send("\x15")
            assert len(records("turn/start")) == 3
            assert len(records("thread/inject_items")) == 4
            assert b"Stale side event" not in t.raw
            t.send("\x11")
        assert not list(Path(home).glob("*.plan-child*"))
    print(
        "PASS  side chat routing, timestamps, simultaneous drafts, resizing, approvals, cancellation and fork recovery"
    )


if __name__ == "__main__":
    if sys.argv[1] == "app-server":
        peer()
    else:
        exercise(str(Path(sys.argv[1]).resolve()))

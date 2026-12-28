#!/usr/bin/env python3
"""Check real composer actions and RPCs against a local, recording Codex peer."""

import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path


def peer():
    def send(**message):
        print(json.dumps(message), flush=True)

    def event(thread, method, **params):
        send(method=method, params=dict(threadId=thread, turnId="same", **params))

    def finish(thread, status="completed"):
        event(thread, "turn/completed", turn=dict(id="same", status=status))

    def reply(thread, message):
        event(thread, "item/agentMessage/delta", itemId="reply", delta=message)

    starts = 0
    goal = None
    for line in sys.stdin:
        with open(os.environ["TRANSCRIPT"], "a") as trace:
            trace.write(line)
        request = json.loads(line)
        method = request.get("method")
        if method == "initialized":
            continue
        rid = request["id"]
        p = request.get("params", {})
        thread = p.get("threadId")
        if not method:
            assert rid == "main-1-4" and request["result"]["decision"] == "decline"
            reply("main", "Approval declined")
            finish("main")
        elif method == "initialize":
            send(id=rid, result={"codexHome": os.environ["CODEX_HOME"]})
        elif method in (
            "fs/createDirectory",
            "thread/backgroundTerminals/clean",
            "thread/unsubscribe",
            "thread/settings/update",
        ):
            send(id=rid, result={})
        elif method == "thread/goal/get":
            send(id=rid, result={"goal": goal})
        elif method == "thread/goal/set":
            goal = dict(goal or {}, **{k: p[k] for k in ("objective", "status") if k in p})
            send(id=rid, result={"goal": goal})
        elif method == "thread/goal/clear":
            goal = None
            send(id=rid, result={"cleared": True})
        elif method == "thread/read":
            assert thread == "missing"
            send(id=rid, error=dict(message="Unknown thread"))
        elif method in ("thread/start", "thread/resume", "thread/fork"):
            if method != "thread/resume":
                starts += 1
                thread = "main" if starts == 1 else f"thread{starts}"
            send(
                id=rid,
                result=dict(
                    thread=dict(id=thread, turns=[]), cwd="/tmp/project", model="fixture", modelProvider="provider"
                ),
            )
        elif method == "config/read":
            send(id=rid, result=dict(config=dict(projects={p.get("cwd") or "/": dict(trust_level="trusted")})))
        elif method == "model/list":
            assert p["includeHidden"] and p["modelProvider"] == "provider"
            levels = [dict(reasoningEffort=name, description=f"About {name}") for name in ("low", "high", "ultra")]
            send(
                id=rid,
                result={
                    "data": [
                        dict(
                            model="fixture",
                            hidden=True,
                            defaultReasoningEffort="low",
                            supportedReasoningEfforts=levels,
                            serviceTiers=[dict(id="priority", name="Fast", description="2x speed, increased usage")],
                        )
                    ]
                },
            )
        elif method == "thread/list":
            # Looking for a name reads pages of 100 in an order that activity can't change.
            assert p.get("sortKey") == ("created_at" if p["limit"] == 100 else "updated_at")
            send(id=rid, result={"data": []})
        elif method == "thread/name/set":
            send(id=rid, result={})
            if p["name"] == "Second thread":
                # A server request may reuse a client's request ID.
                send(
                    method="item/commandExecution/requestApproval",
                    id="main-1-4",
                    params=dict(threadId="main", turnId="same", itemId="req", command="echo original"),
                )
        elif method in ("turn/start", "review/start"):
            send(id=rid, result={"turn": {"id": "same"}})
            if method == "review/start":
                reply(thread, "Review finished")
                finish(thread)
            else:
                reply(thread, f"Active on {thread}")
        elif method == "turn/interrupt":
            send(id=rid, result={})
            finish(thread, "interrupted")
        elif method == "permissionProfile/list":
            assert p["cwd"] == "/tmp/project"
            send(
                id=rid,
                result={
                    "data": [
                        dict(id="permitted", allowed=True),
                        dict(id="blocked", allowed=False),
                        dict(id=":danger-full-access", allowed=True),
                    ]
                },
            )
        elif method == "feedback/save":
            send(id=rid, result={"savedPath": p["savePath"]})
        elif method == "feedback/upload":
            send(id=rid, result={"threadId": "mock-receipt"})
        else:
            raise AssertionError(request)


def exercise(binary):
    from host import Terminal

    down = "\x1b[B"
    accept = down + "\r"
    with tempfile.TemporaryDirectory() as home:
        codex = Path(home, "codex")
        shutil.copyfile(__file__, codex)
        codex.chmod(0o700)
        trace = Path(home, "calls")
        env = dict(
            os.environ,
            PATH=home + os.pathsep + os.environ["PATH"],
            CODEX_HOME=home,
            HOME=home,
            FOREL_CONFIG=home + "/prefs",
            TRANSCRIPT=str(trace),
        )

        def calls(method):
            return [r["params"] for r in map(json.loads, trace.read_text().splitlines()) if r.get("method") == method]

        with Terminal([binary], env, columns=132, rows=30) as t:
            # Startup shows the home screen. Its thread is listed once it is used.
            t.see("What are we building?")
            screen = t.see("fixture")
            assert "New conversation" not in screen, screen
            # Asking for a new thread keeps the blank one, and lists it.
            t.send("/new\r")
            t.see("New conversation")
            assert len(calls("thread/start")) == 1 and "serviceTier" not in calls("thread/start")[0]
            # The peer logs a request a moment after the screen has moved on.
            t.until(lambda s: len(calls("model/list")) == 1)
            t.send("/effort\r")
            t.see("About ultra")
            t.send("\x1b")
            t.see("Ask Codex", absent="About ultra")
            t.send("/fast\r")
            t.see("2x speed, increased usage")
            t.send("/cwd\r")
            t.see("/tmp/project")
            t.send("/feedback\r")
            t.see("may include prompts, paths and code")
            t.send("\r")
            t.see("Ask Codex", absent="Codex diagnostics")
            assert not calls("feedback/upload") and not calls("feedback/save")
            t.send("/feedback\r" + accept)
            t.see("Diagnostics saved to")
            (save,) = calls("feedback/save")
            assert save["threadId"] == "main" and save["includeLogs"]
            # Where stock Codex puts it, in a folder that the server makes first.
            assert Path(save["savePath"]).parent == Path(home, "feedback")
            assert calls("fs/createDirectory") == [dict(path=home + "/feedback", recursive=True)]
            t.send("/feedback\r" + down + down + "\r")
            t.see("mock-receipt")
            assert calls("feedback/upload") == [dict(threadId="main", includeLogs=True, classification="bug")]

            t.send("/permissions blocked\r")
            t.see("Unavailable permission profile")
            t.send("/permissions :danger-full-access\r")
            t.see("Allow full access?")
            t.send("\r")
            t.see("Ask Codex", absent="Allow full access?")
            t.send("/permissions permitted\r")
            t.see("Permission profile  permitted")
            t.send("/goal Reduce latency\r")
            t.see("Goal updated")
            assert calls("thread/goal/set") == [
                dict(threadId="main", origin="user", objective="Reduce latency", status="active")
            ]
            t.send("/goal edit\r")
            t.see("› /goal Reduce latency")
            t.send("\x15/goal clear\r" + accept)
            t.see("Goal cleared")
            assert calls("thread/goal/clear") == [dict(threadId="main", origin="user")]
            t.send("/review check cancellation\r")
            t.see("Review instructions?")
            t.send(accept)
            t.see("Review finished")
            assert calls("review/start") == [
                dict(threadId="main", target=dict(type="custom", instructions="check cancellation"))
            ]

            t.send("hold\r")
            t.see("Active on main")
            assert calls("turn/start")[0]["permissions"] == "permitted"
            assert calls("turn/start")[0]["serviceTier"] == "priority"
            t.see("Fast")
            t.send("/clean\r")
            t.see("Stop background terminals?")
            t.send("\r/stop\r" + accept)
            t.see("Background terminals stopped")
            assert calls("thread/backgroundTerminals/clean") == [dict(threadId="main")]
            assert not calls("turn/interrupt")
            for command in ("compact", "init", "recap", "clear", "archive", "resume"):
                t.send("/" + command + "\r")
                t.see("Wait for the current turn to finish")
                t.see("› /" + command)
                t.send("\x15")
            assert len(calls("thread/start")) == 1 and not calls("thread/compact/start")
            assert all(p.get("sortKey") == "updated_at" for p in calls("thread/list")) and not calls("thread/archive")
            t.send("/new Second thread\r")
            t.see("Needs input")
            assert calls("thread/name/set") == [dict(threadId="thread2", name="Second thread")]
            assert calls("thread/start")[1]["serviceTier"] == "priority"
            t.send("second draft\x18t")
            t.see("Search sessions")
            t.send("\r")
            t.see("echo original", absent="second draft")
            t.answer("n")
            t.see("Approval declined")
            t.send("/threads\r\r")
            t.see("second draft", absent="echo original")

            t.send("\x15/fast off\r")
            t.see("Fast mode off")
            t.send("hold again\r")
            t.see("Active on thread2")
            assert calls("turn/start")[-1]["serviceTier"] == "default"
            t.send("/resume missing\r")
            t.see("Could not switch")
            t.see("Active on thread2")
            t.send("/resume main\r")
            t.see("Approval declined")
            assert calls("thread/read") == [dict(threadId="missing", includeTurns=False)] and not calls("thread/resume")
            t.send("/resume thread2\r")
            t.see("Active on thread2")
            t.send("/interrupt\r")
            t.see("Interrupted.")
            assert calls("turn/interrupt") == [dict(threadId="thread2", turnId="same")]
            # Both remaining threads are idle with no memory-only work.
            t.send("\x11")
    print(
        "PASS  home screen, blank thread, reasoning levels, Fast mode, diagnostics, permissions, goals, custom review, terminal cleanup, busy commands and thread switching"
    )


def whole_frames(binary):
    """A frame that is seen half drawn flashes the last color in every row scrolled in."""
    from host import Terminal

    env = dict(os.environ, TERM="xterm-256color", COLORTERM="truecolor")
    scroll = re.compile(rb"\x1b\[\d*[ST]")
    for answer in (True, False):
        with Terminal([binary, "--demo"], env, columns=100, rows=24) as t:
            end = time.monotonic() + 4
            while b"\x1b[?2026$p" not in t.raw and time.monotonic() < end:
                t.drain()
            if answer:
                t.send("\x1b[?2026;2$y")
                while b"\x1b[?2026h" not in t.raw and time.monotonic() < end:
                    t.drain()
            start = len(t.raw)
            for key in ("\x1b[<64;50;10M",) * 6 + ("\x1b[<65;50;10M",) * 6:
                t.send(key)
                for _ in range(3):
                    t.drain()
            raw = t.raw[start:]
            scrolls = [m.start() for m in scroll.finditer(raw)]
            if answer:
                assert scrolls, "nothing scrolled"
                assert all(raw.rfind(b"\x1b[?2026h", 0, at) > raw.rfind(b"\x1b[?2026l", 0, at) for at in scrolls)
            else:
                assert len(raw) > 500 and not scrolls
            t.send("\x11")


if __name__ == "__main__":
    if sys.argv[1] == "app-server":
        peer()
    else:
        whole_frames(str(Path(sys.argv[1]).resolve()))
        exercise(str(Path(sys.argv[1]).resolve()))

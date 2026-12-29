#!/usr/bin/env python3
"""Scripted app-server used only by tests/workspace.py. Runs no tools."""

import base64
import json
import os
import sys
import threading
import time

wire = threading.Lock()


def send(obj, split=False):
    raw = json.dumps(obj, ensure_ascii=False).encode("utf-8") + b"\n"
    with wire:
        if split:
            at = raw.index("界".encode()) + 1
            os.write(1, raw[:at])
            time.sleep(0.025)
            raw = raw[at:]
        os.write(1, raw)


def read():
    line = sys.stdin.readline()
    if not line:
        sys.exit(0)
    with open(os.environ["TRANSCRIPT"], "a") as f:
        f.write(line)
    req = json.loads(line)
    if req.get("method") == "thread/list" and "sortKey" in req["params"]:
        reply(req, data=[{"id": "saved", "name": "Previous session", "cwd": "/tmp"}])
        return read()
    if req.get("method") == "config/read" and req["params"].get("cwd"):
        reply(req, config={"projects": {os.getcwd(): {"trust_level": "trusted"}}})
        return read()
    # A session is read before it is opened.
    if req.get("method") == "thread/read":
        saved = req["params"]["threadId"] == "saved"
        reply(req, thread={"id": req["params"]["threadId"], "cwd": "/tmp" if saved else os.getcwd()})
        return read()
    return req


def reply(r, **result):
    send({"id": r["id"], "result": result})


def notify(method, split=False, **params):
    send({"method": method, "params": {"threadId": "thread-1", "turnId": "turn-1", **params}}, split)


def event(method, **values):
    notify(method, itemId="reply", **values)


def follow_voice():
    """Pass on what the test writes, so a call can be scripted while it runs."""
    path, seen = os.environ["TRANSCRIPT"] + ".voice", 0
    while True:
        time.sleep(0.02)
        if os.path.exists(path):
            with open(path) as f:
                lines = f.read().split("\n")[:-1]
            for line in lines[seen:]:
                send(json.loads(line))
            seen = len(lines)


def done(status="completed"):
    notify("turn/completed", turn={"id": "turn-1", "status": status, "error": None})


assert sys.argv[1:] == ["app-server", "--stdio"]
reply(read(), userAgent="fake")
assert read()["method"] == "initialized"
first = {"id": "thread-1"}
if os.environ.get("TEST_QUESTIONS"):
    first["turns"] = [
        dict(
            id="turn-1",
            items=[
                dict(id="prompt", type="userMessage", content=[dict(type="text", text="ask")]),
                dict(id="result", type="agentMessage", text="Plan after questions"),
            ],
        )
    ]
if os.environ.get("TEST_HISTORY"):
    first["turns"] = [
        {"id": "setup", "items": [{"type": "plan", "id": "p", "text": "Original requirements"}]},
        {
            "id": "work",
            "items": [
                {"type": "userMessage", "id": "u", "content": [{"type": "text", "text": "Refine"}]},
                {"type": "plan", "id": "p", "text": "New requirements"},
                {
                    "type": "fileChange",
                    "id": "patch",
                    "status": "completed",
                    "changes": [
                        {"path": "state.blood", "kind": {"type": "update"}, "diff": "@@ -1 +1 @@\\n-first\\n+second"}
                    ],
                },
            ],
        },
    ]
reply(
    read(),
    thread=first,
    model="fixture-model",
    modelProvider="fixture",
    cwd=os.environ.get("TEST_REPO", "/tmp/fake-work"),
)
review = 0
plugins = 0
while True:
    r = read()
    method = r["method"]
    if method == "config/read":
        reply(r, config={"model_reasoning_summary": "auto"}, layers=[{"name": {"type": "user"}, "version": "v1"}])
        continue
    if method == "config/value/write":
        if not r["params"]["keyPath"].startswith("projects."):
            assert r["params"]["expectedVersion"] == "v1"
        reply(r, version="v2")
        continue
    if method == "config/batchWrite":
        reply(r, status="ok", version="v1")
        continue
    if method == "model/list":
        reply(r, data=[{"model": "other-model", "description": "A second fixture model"}])
        continue
    if method == "modelProvider/list":
        reply(r, data=[{"id": "openrouter", "name": "OpenRouter"}])
        continue
    if method == "thread/list":
        reply(r, data=[{"id": "saved", "name": "Previous session", "cwd": "/tmp"}])
        continue
    if method in ["thread/resume", "thread/fork", "thread/start"]:
        reply(
            r,
            thread={
                "id": r["params"].get("threadId", "provider-thread"),
                "turns": [
                    {
                        "items": [
                            {
                                "type": "userMessage",
                                "id": "m1",
                                "content": [{"type": "text", "text": "Earlier message"}],
                            },
                            {"type": "agentMessage", "id": "m2", "text": "Restored reply"},
                        ]
                    }
                ],
            },
            model="fixture-model",
            modelProvider=r["params"].get("modelProvider", "fixture"),
            cwd="/tmp",
        )
        continue
    if method == "skills/list":
        reply(r, data=[{"skills": [{"name": "test-skill", "description": "Fixture", "path": "/tmp/SKILL.md"}]}])
        continue
    if method == "mcpServerStatus/list":
        assert r["params"]["threadId"] == "thread-1" and r["params"]["detail"] == "toolsAndAuthOnly"
        if r["params"].get("cursor") is None:
            reply(
                r,
                data=[
                    {
                        "name": "fixture-server",
                        "tools": {"get": {"description": "Read fixture"}},
                        "authStatus": "oAuth",
                    },
                    {"name": "empty", "tools": {}, "authStatus": "unsupported"},
                ],
                nextCursor="more",
            )
        else:
            assert r["params"]["cursor"] == "more"
            reply(
                r,
                data=[
                    {"name": "wide 界", "tools": {f"tool-{i}": {} for i in range(125)}, "authStatus": "oAuth"},
                    {"name": "failed", "tools": {}, "authStatus": "notLoggedIn", "toolsError": "Tool discovery failed"},
                ],
            )
        continue
    if method == "plugin/installed":
        plugins += 1
        assert r["params"]["cwds"] == ["/tmp/fake-work"]
        if plugins == 2:
            send({"id": r["id"], "error": {"code": -1, "message": "Catalog unavailable"}})
        elif plugins == 3:
            time.sleep(0.4)
            reply(r, marketplaces=[])
        elif plugins == 4:
            reply(r, marketplaces=[], unused="x" * (33 * 1024 * 1024))
        else:
            reply(
                r,
                marketplaces=[
                    {
                        "name": "workspace",
                        "plugins": [
                            {
                                "name": "alpha",
                                "installed": True,
                                "enabled": True,
                                "version": "1.0",
                                "largeUnusedMetadata": "x" * 400000,
                            },
                            {
                                "name": "plan-check",
                                "installed": True,
                                "enabled": False,
                                "localVersion": "2.2.0",
                                "interface": {"shortDescription": "Checks implementation plans."},
                            },
                        ],
                    }
                ],
                marketplaceLoadErrors=[{"message": "One marketplace missing"}],
            )
        continue
    if method == "plugin/list":
        reply(r, marketplaces=[])
        continue
    if method == "plugin/read":
        reply(r, plugin=dict(description="Checks implementation plans."))
        continue
    if method == "account/voiceSettings/read":
        reply(
            r,
            selected="ivy",
            voices=[
                dict(voice="ivy", name="Ivy", description="Calm", accent="American", previewUrl=""),
                dict(voice="oak", name="Oak", description="Deep", accent="", previewUrl=""),
            ],
        )
        continue
    if method == "account/voiceSettings/write":
        assert r["params"] == {"voice": "oak"}
        reply(r)
        continue
    if method == "thread/realtime/start":
        p = r["params"]
        assert p["version"] == "v3" and p["outputModality"] == "audio"
        assert p["transport"] == {"type": "webrtc", "sdp": "offer-sdp\r\n"}, p
        reply(r)
        thread = p["threadId"]
        send(
            {"method": "thread/realtime/started", "params": dict(threadId=thread, realtimeSessionId="s", version="v3")}
        )
        send({"method": "thread/realtime/sdp", "params": dict(threadId=thread, sdp="answer-sdp\r\n")})
        if not any(t.name == "voice" for t in threading.enumerate()):
            threading.Thread(target=follow_voice, name="voice", daemon=True).start()
        continue
    if method == "thread/realtime/stop":
        reply(r)
        send({"method": "thread/realtime/closed", "params": dict(threadId=r["params"]["threadId"], reason="requested")})
        continue
    if method == "config/mcpServer/reload":
        reply(r)
        continue
    if r["method"] == "turn/interrupt":
        if review >= 2 or os.environ.get("STALLED_REVIEW"):
            assert r["params"]["turnId"] == "review-delegate"
            if os.environ.get("STALLED_REVIEW"):
                continue
        reply(r)
        done("interrupted")
        continue
    turn = {"id": "turn-1", "status": "inProgress", "error": None}
    if r["method"] == "review/start":
        review += 1
        reply(r, turn=turn, reviewThreadId="thread-1")
        if review > 1 or os.environ.get("STALLED_REVIEW"):
            notify("turn/started", turn={"id": "review-delegate", "status": "inProgress"})
            notify("item/agentMessage/delta", itemId="msg", turnId="review-delegate", delta="Still reviewing")
            continue
        notify("item/completed", item={"id": "review", "type": "exitedReviewMode", "review": "Review complete"})
        done()
        continue
    assert r["method"] == "turn/start"
    prompt = r["params"]["input"][0]["text"]
    if prompt == "bad":
        send({"id": r["id"], "error": {"code": -1, "message": "Rejected turn"}})
        continue
    reply(r, turn=turn)
    notify("turn/started", turn=turn)
    if prompt.startswith("echo "):
        event("item/agentMessage/delta", delta=prompt[5:])
        done()
        continue
    if prompt.startswith("chart "):
        text = "```mermaid\n" + prompt[6:].replace(";", "\n") + "\n```"
        event("item/agentMessage/delta", delta=text[:-3])
        time.sleep(0.15)
        event("item/agentMessage/delta", delta="```")
        done()
        continue
    if prompt == "steering":
        event("item/agentMessage/delta", delta="Running now")
        ids = set()
        for body in ("immediate", "follow-up"):
            steer = read()
            params = steer["params"]
            assert steer["method"] == "turn/steer"
            assert params["threadId"] == "thread-1" and params["expectedTurnId"] == "turn-1"
            assert params["input"][0]["text"] == body
            client = params["clientUserMessageId"]
            assert client and client not in ids
            ids.add(client)
            notify("item/completed", item=dict(type="userMessage", id=body, clientId=client, content=params["input"]))
            reply(steer, turnId="turn-1")
            event("item/agentMessage/delta", delta=" received")
        done()
        continue
    if prompt == "wait":
        continue
    if prompt == "disconnect":
        break
    if prompt == "history":
        event("item/agentMessage/delta", delta="".join(f"line-{i:02}\n" for i in range(50)))
        # The test releases this gate only after entering scrollback.
        for _ in range(500):
            if os.path.exists(os.environ["TRANSCRIPT"] + ".continue"):
                break
            time.sleep(0.01)
        event("item/agentMessage/delta", delta="Fresh output")
        done()
        continue
    if prompt == "media":
        path = os.environ["TEST_IMAGE"]
        with open(path, "rb") as f:
            inline = base64.b64encode(f.read()).decode()
        view = {"type": "imageView", "id": "view", "path": path}
        notify("item/started", item=view)
        notify("item/completed", item=view)
        notify(
            "item/completed",
            item={
                "type": "mcpToolCall",
                "id": "shot",
                "server": "browser",
                "tool": "capture",
                "status": "completed",
                "result": {"content": [{"type": "image", "data": inline, "mimeType": "image/png"}]},
            },
        )
        event(
            "item/agentMessage/delta",
            delta="Open [the site](https://example.com/page) or notes.txt:3 or missing.txt:9\n",
        )
        done()
        continue
    if prompt == "growing":
        # One picture has loaded alone when the next one joins it.
        path = os.environ["TEST_IMAGE"]
        for i, source in enumerate([path, path.replace("one", "two")]):
            view = {"type": "imageView", "id": f"view-{i}", "path": source}
            notify("item/started", item=view)
            notify("item/completed", item=view)
            time.sleep(1.5)
        event("item/agentMessage/delta", delta=f"![Again](<{path}>)\n\nThat was all")
        done()
        continue
    if prompt == "files":
        for i in ["missing", "present"]:
            if i == "present":
                notify(
                    "item/started",
                    item={
                        "id": i,
                        "type": "fileChange",
                        "status": "inProgress",
                        "changes": [{"path": "menu.blood", "kind": {"type": "update"}, "diff": "+pending change"}],
                    },
                )
            send(
                {
                    "method": "item/fileChange/requestApproval",
                    "id": i,
                    "params": {"threadId": "thread-1", "turnId": "turn-1", "itemId": i, "startedAtMs": 0},
                }
            )
            read()
        done()
        continue
    if prompt == "ask":
        send(
            {
                "method": "item/tool/requestUserInput",
                "id": "ask",
                "params": {
                    "threadId": "thread-1",
                    "turnId": "turn-1",
                    "itemId": "question",
                    "isBlocking": True,
                    "questions": [
                        {
                            "header": "Target",
                            "question": "Which platform?",
                            "id": "os",
                            "options": [
                                {"label": "Linux", "description": "Second target"},
                                {"label": "macOS", "description": "Apple Silicon"},
                            ],
                        },
                        {"header": "Title", "id": "name", "question": "Name the library."},
                    ],
                },
            }
        )
        read()
        done()
        continue
    if prompt == "approve":
        for approval_id in ["req-A", 42]:
            send(
                {
                    "method": "item/commandExecution/requestApproval",
                    "id": approval_id,
                    "params": {
                        "itemId": "cmd",
                        "threadId": "thread-1",
                        "turnId": "turn-1",
                        "command": f"echo {approval_id}",
                        "cwd": "/tmp",
                        "startedAtMs": 0,
                    },
                }
            )
        read()
        read()
        send(
            {
                "method": "item/permissions/requestApproval",
                "id": "req-B",
                "params": {"threadId": "thread-1", "turnId": "turn-1", "itemId": "perm"},
            }
        )
        read()
        done()
        continue
    if prompt.startswith("Address the following code review feedback.") and "reject feedback" in prompt:
        notify("turn/completed", turn={"id": "turn-1", "status": "failed", "error": {"message": "Failed feedback"}})
        continue
    if r["params"]["collaborationMode"]["mode"] == "plan":
        if prompt.startswith("freeform"):
            notify("item/completed", item={"id": "reply", "type": "agentMessage", "text": "Try a test first."})
            done()
            continue
        notify("item/plan/delta", itemId="p", delta="## Working proposal")
        time.sleep(0.22)
        notify("item/completed", item={"id": "p", "type": "plan", "text": "## Final plan\n- Inspect"})
        notify("turn/plan/updated", plan=[{"step": "Progress only", "status": "completed"}])
        done()
        continue
    notify("item/agentMessage/delta", threadId="other", itemId="noise", delta="Unrelated thread")
    notify(
        "item/started", item={"id": "cmd", "type": "commandExecution", "command": "rg hello", "status": "inProgress"}
    )
    notify("item/commandExecution/outputDelta", itemId="cmd", delta="search result")
    notify(
        "item/completed",
        item={
            "id": "cmd",
            "type": "commandExecution",
            "command": "rg hello",
            "status": "completed",
            "aggregatedOutput": "search result",
        },
    )
    notify("turn/diff/updated", diff="diff --git a/app.ts b/app.ts\n@@ -1 +1 @@\n-old value\n+new value\n")
    event("item/agentMessage/delta", delta="Hello 界", split=True)
    time.sleep(0.16)
    notify(
        "item/completed",
        item={"id": "reply", "type": "agentMessage", "text": "**Done**\n\u001b]52;evil\u0007\n" + prompt},
    )
    done()

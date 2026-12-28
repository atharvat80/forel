#!/usr/bin/env python3
"""Nobody grants more access than they meant to, against a scripted peer."""

import json
import sys
import tempfile
import time
import traceback
from pathlib import Path

from host import Terminal
from parity import TALK, Codex, leave


def ask(codex, rid, **params):
    """A request from Codex, which unlike a notification expects an answer."""
    fields = dict(id=rid, method="item/commandExecution/requestApproval", params=params)
    with open(codex.home / "say", "a") as f:
        f.write(json.dumps(fields) + "\n")


def answers(codex, rid):
    lines = (codex.home / "calls").read_text().splitlines(True)
    found = [json.loads(x) for x in lines if x.endswith("\n")]
    return [x["result"] for x in found if x.get("id") == rid and "result" in x]


def place(screen, text):
    for y, row in enumerate(screen.split("\n")):
        if text in row:
            return row.index(text), y
    raise AssertionError(f"Missing {text!r}\n{screen}")


def wider_click(binary, home):
    codex = Codex(home, threads=dict(main=dict(turns=TALK)))
    with Terminal([binary, "resume", "main"], codex.env, columns=100, rows=34) as t:
        t.see("Reply to Third")
        t.idle()
        t.send("start\r")
        t.see("Working")
        ask(
            codex,
            "one",
            threadId="main",
            turnId="live",
            itemId="i",
            command="make clean",
            availableDecisions=["accept", "acceptForSession", "decline"],
        )
        screen = t.until(lambda s: "Allow this session" in s and "stop typing" not in s)
        t.click(*place(screen, "Allow this session"))
        screen = t.see("again to confirm")
        assert not answers(codex, "one")
        time.sleep(0.4)
        t.click(*place(screen, "again to confirm"))
        t.until(lambda s: answers(codex, "one"))
        assert answers(codex, "one") == [dict(decision="acceptForSession")]
        leave(t)


def refused_access(binary, home):
    profiles = {"permissionProfile/list": dict(data=[dict(id=":read-only", allowed=False)])}
    reply = dict(main=dict(activePermissionProfile=dict(id=":workspace"), approvalsReviewer="user"))
    codex = Codex(home, threads=dict(main=dict(turns=TALK)), results=profiles, reply=reply)
    with Terminal([binary, "resume", "main"], codex.env, columns=100, rows=34) as t:
        t.see("Reply to Third")
        t.idle()
        t.send("start\r")
        t.until(lambda s: codex.calls("turn/start"))
        t.see("Working")
        t.send("only read this\t")
        t.see("only read this")
        t.send("/permissions :read-only\r")
        t.see("Unavailable permission profile")
        codex.say("turn/completed", threadId="main", turn=dict(id="live", status="completed"))
        t.see("Paused", absent="Working")
        time.sleep(0.3)
        t.drain()
        assert len(codex.calls("turn/start")) == 1, codex.calls("turn/start")
        t.send("/queue\r")
        t.see("Can still change: This folder")
        t.see("Send now")
        t.send("\r")
        t.see("› only read this")
        t.send("\x15")
        leave(t)


def outside_settings(binary, home):
    reply = dict(main=dict(activePermissionProfile=dict(id=":workspace"), approvalsReviewer="user"))
    codex = Codex(home, threads=dict(main=dict(turns=TALK)), reply=reply)
    with Terminal([binary, "resume", "main"], codex.env, columns=150, rows=40) as t:
        t.see("Reply to Third")
        t.idle()
        settings = dict(
            cwd=str(home),
            model="outside-model",
            modelProvider="fixture",
            effort="high",
            serviceTier=None,
            approvalPolicy="never",
            approvalsReviewer="user",
            sandboxPolicy=dict(type="readOnly"),
            activePermissionProfile=dict(id=":read-only"),
            collaborationMode=dict(mode="plan", settings=dict(model="outside-model")),
        )
        codex.say("thread/settings/updated", threadId="main", threadSettings=settings)
        t.see("outside-model")
        t.see("Plan")
        t.send("go on\r")
        t.until(lambda s: codex.calls("turn/start"))
        sent = codex.calls("turn/start")[0]
        sent = sent.get("params", sent)
        mode = sent["collaborationMode"]
        assert mode["mode"] == "plan" and mode["settings"]["model"] == "outside-model", sent
        assert mode["settings"]["reasoning_effort"] == "high", sent
        assert not {"permissions", "approvalPolicy", "serviceTier"} & set(sent), sent
        codex.say("turn/completed", threadId="main", turn=dict(id="live", status="completed"))
        t.idle()
        leave(t)


def access_taken_away(binary, home):
    profiles = {"permissionProfile/list": dict(data=[dict(id=":danger-full-access", allowed=True)])}
    reply = dict(main=dict(activePermissionProfile=dict(id=":workspace"), approvalsReviewer="user"))
    codex = Codex(home, threads=dict(main=dict(turns=TALK)), results=profiles, reply=reply)
    with Terminal([binary, "resume", "main"], codex.env, columns=100, rows=34) as t:
        t.see("Reply to Third")
        t.idle()
        t.send("/permissions :danger-full-access\r")
        t.see("Cancel")
        t.send("\x1b[B\r")
        t.see("Reply to Third", absent="Cancel")
        t.send("start\r")
        t.until(lambda s: codex.calls("turn/start"))
        assert "danger" in str(codex.calls("turn/start")[0])
        codex.say("turn/completed", threadId="main", turn=dict(id="live", status="completed"))
        t.see("start", absent="Working")
        settings = dict(
            model="outside-model",
            modelProvider="fixture",
            effort=None,
            serviceTier=None,
            approvalPolicy="on-request",
            approvalsReviewer="user",
            sandboxPolicy=dict(type="readOnly"),
            activePermissionProfile=dict(id=":read-only"),
        )
        codex.say("thread/settings/updated", threadId="main", threadSettings=settings)
        t.see("outside-model")
        t.send("/new\r")
        t.until(lambda s: codex.calls("thread/start"))
        assert "danger" not in str(codex.calls("thread/start")), codex.calls("thread/start")
        t.idle()
        leave(t)


cases = [
    (wider_click, "a wider approval takes two clicks"),
    (refused_access, "a refused permission change keeps the queue back"),
    (outside_settings, "settings changed elsewhere are used by the next turn"),
    (access_taken_away, "access taken away elsewhere stays away"),
]


if __name__ == "__main__":
    failed = False
    for run, name in cases:
        if sys.argv[2:] and run.__name__ not in sys.argv[2:]:
            continue
        with tempfile.TemporaryDirectory() as folder:
            try:
                run(str(Path(sys.argv[1]).resolve()), Path(folder))
                print(f"PASS  {name}")
            except BaseException:  # noqa: BLE001 - every failure is printed
                failed = True
                print(f"FAIL  {name}")
                traceback.print_exc()
    sys.exit(failed)

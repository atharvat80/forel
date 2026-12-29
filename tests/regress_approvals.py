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
        t.see("Allow this session")
        # A card that has just appeared takes no clicks.
        time.sleep(1.2)
        screen = t.screen()
        t.click(*place(screen, "Allow this session"))
        screen = t.see("↵ to confirm")
        assert not answers(codex, "one")
        time.sleep(0.4)
        t.click(*place(screen, "to confirm"))
        t.until(lambda s: answers(codex, "one"))
        assert answers(codex, "one") == [dict(decision="acceptForSession")]
        leave(t)


def double_click(binary, home):
    """The second click of two must not allow what the first one revealed."""
    codex = Codex(home, threads=dict(main=dict(turns=TALK)))
    with Terminal([binary, "resume", "main"], codex.env, columns=100, rows=24) as t:
        t.see("Reply to Third")
        t.idle()
        t.send("start\r")
        t.see("Working")
        command = "\n".join(f"echo line-{i}" for i in range(14))
        ask(
            codex,
            "one",
            threadId="main",
            turnId="live",
            itemId="i",
            command=command,
            availableDecisions=["accept", "decline"],
        )
        at = place(t.see("Read more"), "Read more")
        for _ in range(2):
            t.click(*at)
            time.sleep(0.1)
        screen = t.see("Allow once")
        time.sleep(0.3)
        assert not answers(codex, "one")
        # Once it has been there for a while, a click means it.
        time.sleep(1.2)
        t.click(*place(screen, "Allow once"))
        t.until(lambda s: answers(codex, "one"))
        assert answers(codex, "one") == [dict(decision="accept")]
        leave(t)


def many_choices(binary, home):
    """More choices than the smallest window has rows for wait behind More."""
    codex = Codex(home, threads=dict(main=dict(turns=TALK)))
    with Terminal([binary, "resume", "main"], codex.env, columns=36, rows=13) as t:
        t.see("Ask Codex")
        t.send("start\r")
        t.see("Working")
        rules = [dict(acceptWithExecpolicyAmendment=dict(execpolicy_amendment=["echo", str(i)])) for i in range(3)]
        choices = ["accept", "acceptForSession", *rules, "decline", "cancel"]
        ask(codex, "one", threadId="main", turnId="live", itemId="i", command="echo hello", availableDecisions=choices)
        t.see("Ctrl-X q")
        t.send("\x18q")
        t.see("Read more")
        for _ in range(8):
            if "Allow once" not in t.screen():
                t.send("\x1b[6~")
                time.sleep(0.1)
        t.see("Allow once")
        t.send("m")
        t.see("m More", absent="Allow once")
        # What is out of sight takes no key.
        t.send("y")
        time.sleep(0.3)
        assert not answers(codex, "one")
        t.send("\x1b")
        t.see("Allow once")
        t.send("y")
        t.until(lambda s: answers(codex, "one"))
        assert answers(codex, "one") == [dict(decision="accept")]
        leave(t)


def typed_words(binary, home):
    """A message written beside an approval is a message, however it is typed."""
    codex = Codex(home, threads=dict(main=dict(turns=TALK)))
    with Terminal([binary, "resume", "main"], codex.env, columns=100, rows=34) as t:
        t.see("Reply to Third")
        t.idle()
        t.send("start\r")
        t.see("Working")
        choices = ["accept", "acceptForSession", "decline"]
        ask(codex, "one", threadId="main", turnId="live", itemId="i", command="make clean", availableDecisions=choices)
        for words in ["yellow", "my plan", "apply it", "no, wait"]:
            t.see("Ctrl-X q to review")
            for letter in words:
                t.send(letter)
                time.sleep(0.08)
            t.see(words)
            time.sleep(1.2)
            assert not answers(codex, "one"), words
            for _ in words:
                t.send("\x7f")
            t.see("Ctrl-X q to review", absent=words)
        t.send("half a message")
        # Holding a key is no second step.
        t.answer("a")
        for _ in range(40):
            t.send("a")
            time.sleep(0.03)
        t.see("↵ to confirm")
        assert not answers(codex, "one")
        t.send("\x1b")
        t.see("y Allow once", absent="to confirm")
        t.send("\x1b")
        t.see("Ctrl-X q to review")
        t.send("y")
        t.see("half a messagey")
        assert not answers(codex, "one")
        t.answer("y")
        t.until(lambda s: answers(codex, "one"))
        assert answers(codex, "one") == [dict(decision="accept")]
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
    (double_click, "a double click on Read more allows nothing"),
    (many_choices, "choices that do not fit a small window wait behind More"),
    (typed_words, "a message begun beside an approval answers nothing"),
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

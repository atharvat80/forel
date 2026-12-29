#!/usr/bin/env python3
"""What Codex says ends up in the right place, and is never shown as more certain than it is."""

import json
import sys
import tempfile
import time
import traceback
from pathlib import Path

from host import Terminal
from parity import TALK, Codex, leave, message

BACKSPACE = "\x7f"


def replies(codex):
    """Everything sent back for a request that Codex made."""
    lines = (codex.home / "calls").read_text().splitlines(True)
    found = [json.loads(x) for x in lines if x.endswith("\n")]
    return [x["result"] for x in found if "result" in x]


def ask(codex, rid, method, **params):
    with open(codex.home / "say", "a") as f:
        f.write(json.dumps(dict(id=rid, method=method, params=params)) + "\n")


def limited_form(binary, home):
    codex = Codex(home, threads=dict(main=dict(turns=TALK)))
    with Terminal([binary, "resume", "main"], codex.env, columns=100, rows=34) as t:
        t.see("Reply to Third")
        t.idle()
        fields = dict(count=dict(type="integer", minimum=1, maximum=5), name=dict(type="string", maxLength=3))
        form = dict(threadId="main", turnId=None, serverName="tracker", mode="form", message="How many?")
        schema = dict(type="object", required=["count", "name"], properties=fields)
        ask(codex, 70, "mcpServer/elicitation/request", **form, requestedSchema=schema)
        t.see("From 1 to 5")
        t.see("↵ Next", absent="Ctrl-X q to")
        t.send("42\r")
        t.see("At most 5")
        assert not replies(codex)
        t.send(BACKSPACE + "\r")
        t.see("At most 3 characters")
        t.send("界界界界\r")
        t.see("not 4")
        assert not replies(codex)
        t.send(BACKSPACE + "\r")
        t.until(lambda s: replies(codex))
        assert replies(codex) == [dict(action="accept", content=dict(count=4, name="界界界"), _meta=None)]
        leave(t)


def archived_elsewhere(binary, home):
    codex = Codex(home, threads=dict(main=dict(turns=TALK)))
    with Terminal([binary, "resume", "main"], codex.env, columns=100, rows=34) as t:
        t.see("Reply to Third")
        t.idle()
        t.send("my draft")
        t.see("my draft")
        codex.say("thread/archived", threadId="main")
        t.see("Archived in another window")
        t.send("\r")
        t.see("New conversation")
        assert not codex.calls("turn/start")
        t.send("\r")
        t.until(lambda s: codex.calls("thread/unarchive") == [dict(threadId="main")])
        t.see("open again")
        assert len(codex.calls("thread/resume")) == 2
        t.see("my draft", absent="Archived in another")
        t.send("\r")
        t.until(lambda s: codex.calls("turn/start"))
        assert codex.calls("turn/start")[0]["threadId"] == "main"
        leave(t)


def deleted_elsewhere(binary, home):
    codex = Codex(home, threads=dict(main=dict(turns=TALK)))
    with Terminal([binary, "resume", "main"], codex.env, columns=100, rows=34) as t:
        t.see("Reply to Third")
        t.idle()
        t.send("my draft")
        t.see("my draft")
        codex.say("thread/deleted", threadId="main")
        t.see("Deleted in another window")
        t.send("\r")
        t.see("Takes your draft along")
        t.send("\r")
        t.until(lambda s: codex.calls("thread/start"))
        t.see("my draft", absent="Reply to Third")
        t.idle()
        assert not codex.calls("turn/start")
        t.send("\r")
        t.until(lambda s: codex.calls("turn/start"))
        assert codex.calls("turn/start")[0]["threadId"] == "new1"
        leave(t)


def two_goals(binary, home):
    codex = Codex(home, threads=dict(main=dict(turns=TALK)), silent=["thread/goal/get"])
    with Terminal([binary, "resume", "main"], codex.env, columns=100, rows=34) as t:
        t.see("Reply to Third")
        t.idle()
        t.send("/goal First aim\r")
        t.until(lambda s: codex.calls("thread/goal/get"))
        t.send("/goal Second aim\r")
        t.see("still setting the last goal")
        t.see("› /goal Second aim")
        # The peer ends at the next request, because it can't read this.
        (codex.home / "rules").write_text("gone")
        t.send("\x15/mcp\r")
        t.see("Codex disconnected")
        t.send("\x1b")
        t.see("Your goal is back as a draft")
        t.see("› /goal First aim")
        assert not codex.calls("thread/goal/set")
        leave(t)


def recovery_preview(binary, home):
    codex = Codex(home, threads=dict(main=dict(turns=TALK)), silent=["thread/resume", "thread/turns/list"])
    turns = [dict(message(str(i), f"Page {i:02}"), itemsView="full") for i in range(20)]

    def reply(method, **body):
        lines = (home / "calls").read_text().splitlines(True)
        calls = [json.loads(x) for x in lines if x.endswith("\n")]
        rid = next(x["id"] for x in reversed(calls) if x.get("method") == method)
        with (home / "say").open("a") as f:
            f.write(json.dumps(dict(id=rid, **body)) + "\n")

    with Terminal([binary, "resume", "main"], codex.env, columns=90, rows=20) as t:
        t.until(lambda s: codex.calls("thread/resume"))
        reply("thread/resume", error=dict(code=-32099, message="large", data=dict(thread="main")))
        t.until(lambda s: len(codex.calls("thread/resume")) == 2)
        assert codex.calls("thread/resume")[-1]["initialTurnsPage"]["limit"] == 10
        started = time.monotonic()
        reply(
            "thread/resume",
            result=dict(
                cwd=str(home),
                thread=dict(id="main", historyMode="legacy", status=dict(type="idle")),
                initialTurnsPage=dict(data=list(reversed(turns[10:]))),
            ),
        )
        t.see("Reply to Page 19")
        preview_ms = (time.monotonic() - started) * 1000
        t.see("Loading older history")
        delays = []
        for i, ch in enumerate("draft"):
            started = time.monotonic()
            t.send(ch)
            t.see("› " + "draft"[: i + 1])
            delays.append((time.monotonic() - started) * 1000)
        print(f"Recovery PTY including settle waits, preview {preview_ms:.1f} ms, worst key {max(delays):.1f} ms")
        t.send(" during recovery\r")
        t.see("Draft kept")
        t.send("\x1b[5~" * 6)
        t.see("Reply to Page 10")
        t.send("\x18b")
        t.see("Search sessions")
        t.send("\x1b")
        t.see("Reply to Page 10")
        assert not codex.calls("turn/start")
        reply("thread/turns/list", result=dict(data=turns[:10], nextCursor="more"))
        t.until(lambda s: len(codex.calls("thread/turns/list")) == 2)
        reply("thread/turns/list", result=dict(data=turns[10:], nextCursor=None))
        t.see("Reply to Page 10", absent="Loading older history")
        t.see("draft during recovery")
        assert not codex.calls("turn/start")
        leave(t)


cases = [
    (recovery_preview, "recent history stays readable while older pages wait and the draft stays local"),
    (limited_form, "a form shows its limits and sends nothing outside them"),
    (archived_elsewhere, "a conversation archived elsewhere keeps its draft and can be opened again"),
    (deleted_elsewhere, "a draft in a conversation deleted elsewhere can be sent in a new one"),
    (two_goals, "a second goal waits for the first, which comes back when the connection ends"),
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

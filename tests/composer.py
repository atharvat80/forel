#!/usr/bin/env python3
"""Exercise recovery and attachments against a disposable recording peer."""

import base64
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path


def peer():
    def send(**message):
        print(json.dumps(message), flush=True)

    def event(method, **params):
        send(method=method, params=dict(threadId="thread", turnId="turn", **params))

    rejected = set()
    for line in sys.stdin:
        with open(os.environ["TRANSCRIPT"], "a") as log:
            log.write(line)
        request = json.loads(line)
        method = request["method"]
        if method == "initialized":
            continue
        rid = request["id"]
        if method == "thread/start":
            send(id=rid, result=dict(thread=dict(id="thread", turns=[]), model="fixture", cwd=os.environ["HOME"]))
        elif method == "config/read" and request["params"].get("cwd"):
            projects = {request["params"]["cwd"]: dict(trust_level="trusted")}
            send(id=rid, result=dict(config=dict(projects=projects)))
        elif method == "thread/list":
            send(id=rid, result=dict(data=[]))
        elif method == "skills/list":
            skill = dict(name="test-skill", path="/tmp/SKILL.md", description="Fixture")
            send(id=rid, result=dict(data=[dict(skills=[skill])]))
        elif method in ("turn/start", "review/start"):
            params = request["params"]
            text = "review" if method == "review/start" else params["input"][0]["text"]
            if text in ("/quit", "review") and text not in rejected:
                rejected.add(text)
                send(id=rid, error=dict(code=-1, message=f"Rejected {text}"))
                continue
            send(id=rid, result=dict(turn=dict(id="turn")))
            event("item/agentMessage/delta", itemId="msg", delta=f"Received {text}")
            if text != "wait":
                event("turn/completed", turn=dict(id="turn", status="completed"))
        elif method == "turn/interrupt":
            send(id=rid, result={})
            event("turn/completed", turn=dict(id="turn", status="interrupted"))
        else:
            send(id=rid, result={})


def exercise(binary):
    from host import Terminal

    down = "\x1b[B"
    with tempfile.TemporaryDirectory() as home:
        codex = Path(home, "codex")
        shutil.copyfile(__file__, codex)
        codex.chmod(0o700)
        Path(home, "python3").symlink_to(sys.executable)
        log = Path(home, "calls")
        env = dict(os.environ, PATH=home, HOME=home, CODEX_HOME=home, FOREL_CONFIG=home + "/prefs", TRANSCRIPT=str(log))
        png = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIW2P4//8/AwAI/AL+KDvijgAAAABJRU5ErkJggg=="
        )
        for name in ("one.png", "two files.png"):
            Path(home, name).write_bytes(png)

        def calls(method):
            return [r["params"] for r in map(json.loads, log.read_text().splitlines()) if r.get("method") == method]

        with Terminal([binary], env, columns=96, rows=27) as t:
            t.see("fixture")
            t.send("/skills\r")
            t.see("test-skill")
            t.send("\r")
            t.see("$test-skill")
            # The whole edit and send can reach the host in one terminal read.
            t.send("\x03hello\r")
            t.see("Received hello")
            assert calls("turn/start")[0]["input"] == [dict(type="text", text="hello")]

            t.send("/attach missing.png\r")
            t.see("Image missing")
            t.see("/attach missing.png")
            t.send("\x03/attach codex\r")
            t.see("Use PNG, JPEG, GIF or WebP")
            t.send("\x03/attach one.png\r/attach two files.png\r/skills\r")
            t.see("test-skill")
            t.send("\r")
            screen = t.see("$test-skill").splitlines()
            row = next(i for i, line in enumerate(screen) if "one.png  ✕   two files.png  ✕   1 skill" in line)
            t.click(screen[row].index("two files.png"), row)
            t.see("two files.png")
            t.send(down * 2 + "\r")
            t.see("$test-skill", absent="Mention file")
            t.send("check\r")
            t.see("Received $test-skill check")
            assert calls("turn/start")[1]["input"] == [
                dict(type="text", text="$test-skill check"),
                dict(type="localImage", path=home + "/two files.png"),
                dict(type="skill", name="test-skill", path="/tmp/SKILL.md"),
            ]

            t.send("//quit\r")
            t.see("Rejected /quit")
            t.see("//quit")
            t.send("\r")
            t.see("Received /quit")
            assert calls("turn/start")[2] == calls("turn/start")[3]

            t.send("/review inspect one file\r" + down + "\r")
            t.see("Rejected review")
            t.see("/review inspect one file")
            t.send("\r")
            t.see("Start review")
            assert len(calls("review/start")) == 1 and len(calls("turn/start")) == 4
            t.send(down + "\r")
            t.see("Received review")
            assert calls("review/start")[0] == calls("review/start")[1]

            t.send("/vim\riwait\r")
            t.see("Received wait")
            t.send("draft\x1b")
            t.see("NORMAL")
            assert not calls("turn/interrupt")
            t.send("\x03")
            t.see("Ctrl-Z Restore", absent="draft")
            assert not calls("turn/interrupt")
            t.send("\x1a")
            t.see("draft")
            t.send("\x1b")
            t.see("Interrupted.")
            assert len(calls("turn/interrupt")) == 1
            # Ctrl-C right after an interrupt leaves the draft alone.
            t.send("\x03")
            t.idle()
            assert "draft" in t.screen()
            time.sleep(2.1)
            t.send("\x03")
            t.see("Ctrl-Z Restore")
            t.send("\x11")
    print("PASS  composer retry, review confirmation, image validation, skill removal and Vim Esc")


if __name__ == "__main__":
    if sys.argv[1] == "app-server":
        peer()
    else:
        exercise(str(Path(sys.argv[1]).resolve()))

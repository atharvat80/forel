#!/usr/bin/env python3
"""One pipe pair serves every tab: nothing lost, repeated or reordered, and never a frozen keyboard."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

# Any lost, doubled or moved piece of this shows.
LONG = "BIG " + " ".join(f"{i:06}é" for i in range(60_000)) + " END"
MARK = b"BIG 000000"


def peer():
    """Writes what the test puts in `say`, byte for byte, and logs every byte it reads.

    A zero byte there means to exit at once.

    While `mute` exists it answers nothing. While `hold` exists it stops
    reading as soon as a line with the long text has begun.
    """
    home = Path(os.environ["PEER"])

    def send(**fields):
        os.write(1, json.dumps(fields).encode() + b"\n")

    def follow():
        with open(home / "say", "rb") as script:
            while True:
                data = script.read(65536)
                text, ends, _ = data.partition(b"\0")
                while text:
                    text = text[os.write(1, text) :]
                if ends:
                    os._exit(0)
                if not data:
                    time.sleep(0.005)

    def answer(line):
        request = json.loads(line)
        if "id" not in request or "method" not in request or (home / "mute").exists():
            return
        method, params, rid = request["method"], request.get("params") or {}, request["id"]
        if method in ("thread/start", "thread/resume"):
            name = params.get("threadId", "main")
            said = [dict(type="agentMessage", id="a", text=f"Welcome to {name}")]
            thread = dict(id=name, name=name, turns=[dict(id="old", status="completed", items=said)])
            send(id=rid, result=dict(thread=thread, cwd=os.getcwd(), model="fixture", modelProvider="provider"))
        elif method == "thread/read":
            send(id=rid, result=dict(thread=dict(id=params["threadId"], name=params["threadId"], cwd=os.getcwd())))
        elif method == "config/read" and params.get("cwd"):
            send(id=rid, result=dict(config=dict(projects={params["cwd"]: dict(trust_level="trusted")})))
        elif method == "turn/start":
            turn = dict(id="turn-" + params["threadId"])
            send(id=rid, result=dict(turn=turn))
        elif method == "turn/steer":
            send(id=rid, result=dict(turnId=params["expectedTurnId"]))
        else:
            send(id=rid, result=dict(data=[]))

    threading.Thread(target=follow, daemon=True).start()
    rest = b""
    with open(home / "read", "ab", buffering=0) as log:
        while data := os.read(0, 4096):
            log.write(data)
            *lines, rest = (rest + data).split(b"\n")
            for line in lines:
                answer(line)
            while MARK in rest and (home / "hold").exists():
                (home / "held").touch()
                time.sleep(0.005)
    os._exit(0)


class Codex:
    def __init__(self, home):
        self.home = home
        shutil.copyfile(__file__, home / "codex")
        (home / "codex").chmod(0o700)
        (home / "say").touch()
        self.env = dict(
            os.environ,
            PATH=f"{home}:{os.environ['PATH']}",
            HOME=str(home),
            CODEX_HOME=str(home),
            PEER=str(home),
            FOREL_CONFIG=str(home / "prefs"),
        )

    def raw(self, data):
        with open(self.home / "say", "ab", buffering=0) as f:
            f.write(data)

    def say(self, method, **params):
        self.raw(event(method, **params))

    def requests(self):
        """Every whole line the peer has read. Each must be one valid message."""
        data = (self.home / "read").read_bytes()
        return [json.loads(x) for x in data[: data.rfind(b"\n") + 1].splitlines()]


def event(method, **params):
    return json.dumps(dict(method=method, params=params)).encode() + b"\n"


def wait(check, timeout=5):
    end = time.monotonic() + timeout
    while not check():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.01)


def cpu(process):
    """Seconds of processor time used so far."""
    text = subprocess.run(
        ["ps", "-o", "time=", "-p", str(process.pid)], capture_output=True, text=True, check=True
    ).stdout
    total = 0.0
    for part in text.strip().replace("-", ":").split(":"):
        total = total * 60 + float(part)
    return total


def two_tabs(t):
    t.see("Welcome to main")
    t.idle()
    t.send("/resume side\r")
    t.see("Welcome to side", absent="Welcome to main")
    t.idle()


def switch(t, name):
    t.send(f"/resume {name}\r")
    t.see(f"Welcome to {name}", timeout=2)


def leave(t):
    t.send("\x11")
    t.until(lambda s: "Quit" in s or t.process.poll() is not None)
    if t.process.poll() is None:
        t.send("\x1b[B\r")


def paste(text):
    return f"\x1b[200~{text}\x1b[201~"


def esc_sends_now(binary, home):
    from host import Terminal

    codex = Codex(home)

    def sent():
        return [
            (x["method"], "".join(part.get("text", "") for part in x["params"].get("input", [])))
            for x in codex.requests()
            if x["method"].startswith("turn/")
        ]

    with Terminal([binary, "resume", "main"], codex.env, columns=110, rows=34) as t:
        t.see("Welcome to main")
        t.idle()
        t.send("start\r")
        t.see("Working")
        t.send("first\r")
        t.see("Esc to send now")
        t.send("second\r")
        wait(lambda: len(sent()) == 3)
        t.send("later\t")
        t.see("Queued")
        t.send("\x1b")
        wait(lambda: ("turn/interrupt", "") in sent())
        codex.say("turn/completed", threadId="main", turn=dict(id="turn-main", status="interrupted"))
        wait(lambda: len(sent()) == 5)
        t.see("Queued", absent="Esc to send now")
        codex.say("turn/completed", threadId="main", turn=dict(id="turn-main", status="completed"))
        wait(lambda: len(sent()) == 6)
        codex.say("turn/completed", threadId="main", turn=dict(id="turn-main", status="completed"))
        t.idle()
        leave(t)
    assert sent() == [
        ("turn/start", "start"),
        ("turn/steer", "first"),
        ("turn/steer", "second"),
        ("turn/interrupt", ""),
        ("turn/start", "first\n\nsecond"),
        ("turn/start", "later"),
    ], sent()


def stalled_reader(binary, home):
    from host import Terminal

    codex = Codex(home)
    with Terminal([binary, "resume", "main"], codex.env, columns=110, rows=34) as t:
        two_tabs(t)
        t.send("start side\r")
        t.see("Working")
        wait(lambda: any(x.get("method") == "turn/start" for x in codex.requests()))
        (home / "hold").touch()
        t.send(paste(LONG))
        t.see("[")
        t.send("\r")
        wait((home / "held").exists)
        time.sleep(0.2)
        # The peer sits in the middle of the line, and the rest does not fit the pipe.
        t.send("typed while stuck")
        t.see("typed while stuck", timeout=1)
        t.send("\x15")
        t.see("Working", absent="typed while stuck", timeout=1)
        used, start = cpu(t.process), time.monotonic()
        time.sleep(1.5)
        share = (cpu(t.process) - used) / (time.monotonic() - start)
        assert share < 0.5, f"{share:.0%} of a core while waiting"
        switch(t, "main")
        t.send("/rename Behind the paste\r")
        t.send("/resume side\r")
        t.see("start side", timeout=2)
        # Esc would send the waiting text again as a turn of its own.
        t.send("\x03")
        t.see("Stopping", timeout=1)
        (home / "hold").unlink()
        wait(lambda: any(x.get("method") == "turn/interrupt" for x in codex.requests()))
        codex.say("turn/completed", threadId="side", turn=dict(id="turn-side", status="interrupted"))
        t.idle()
        leave(t)
    data = (home / "read").read_bytes()
    assert data.endswith(b"\n"), data[-80:]
    found = codex.requests()
    ids = [json.dumps(x["id"]) for x in found if "id" in x]
    assert len(ids) == len(set(ids)), "a request arrived twice"
    order = [
        (x["method"], x["params"]["threadId"])
        for x in found
        if x["method"].startswith("turn/") or "name" in x["method"]
    ]
    assert order == [
        ("turn/start", "side"),
        ("turn/steer", "side"),
        ("thread/name/set", "main"),
        ("turn/interrupt", "side"),
    ], order
    steer = next(x for x in found if x["method"] == "turn/steer")
    assert steer["params"]["input"][0]["text"] == LONG
    # Each tab numbers its requests from 3, so a gap would be a lost one.
    for prefix in ('"main-1-', ""):
        numbers = [
            int(re.sub(r"\D", "", x.removeprefix(prefix))) for x in ids if x.startswith(prefix or tuple("0123456789"))
        ]
        numbers = [n for n in numbers if n > 2]
        assert numbers and numbers == list(range(3, 3 + len(numbers))), numbers


def force_stop(binary, home):
    from host import Terminal

    codex = Codex(home)
    (home / "hold").touch()
    with Terminal([binary, "resume", "main"], codex.env, columns=110, rows=34) as t:
        t.see("Welcome to main")
        t.idle()
        t.send(paste(LONG))
        t.see("[")
        t.send("\r")
        wait((home / "held").exists)
        t.send("\x1b")
        t.see("Stopping", timeout=1)
        t.see("Force stop", timeout=7)
        t.send("\x03")
        t.see("Stopped this workspace", timeout=1)
        t.see("Delivery unconfirmed")
        # The message can still be edited, and nothing sends it by itself.
        t.send("/queue\r")
        s = t.see("Paused  Disconnected")
        assert s.count("BIG 000000") == 1 and "Queue    1 / 2" in s, s
        t.send("\x1b")
        leave(t)


def quit_while_stalled(binary, home):
    from host import Terminal

    codex = Codex(home)
    (home / "hold").touch()
    with Terminal([binary, "resume", "main"], codex.env, columns=110, rows=34) as t:
        t.see("Welcome to main")
        t.idle()
        t.send(paste(LONG))
        t.see("[")
        t.send("\r")
        wait((home / "held").exists)
        leave(t)
        start = time.monotonic()
        while t.process.poll() is None:
            t.drain(0.02)
            assert time.monotonic() - start < 2, "quitting waited for the peer"


def oversized_line(binary, home):
    from host import Terminal

    codex = Codex(home)
    with Terminal([binary, "resume", "main"], codex.env, columns=110, rows=34) as t:
        two_tabs(t)
        # A reply would end the long line, or be the next line a tab gets.
        (home / "mute").touch()
        time.sleep(0.3)
        codex.raw(b'{"method":"x","params":{"pad":"' + b"y" * 34_000_000)
        t.see("Skipped an oversized", timeout=12)
        switch(t, "main")
        # The end of that line, then lines for both tabs.
        codex.raw(b"y" * 100_000 + b'"}}\n' + event("thread/name/updated", threadId="main", threadName="First name"))
        t.see("First name")
        switch(t, "side")
        codex.say("thread/name/updated", threadId="side", threadName="Second name")
        t.see("Second name")
        assert t.screen().count("Skipped an oversized") == 1
        # With the line over, the app sleeps again.
        t.idle()
        time.sleep(0.5)
        used = cpu(t.process)
        time.sleep(1)
        assert cpu(t.process) - used < 0.3, "still awake after the line ended"
        leave(t)


def last_words(binary, home, tabs):
    from host import Terminal

    codex = Codex(home)
    with Terminal([binary, "resume", "main"], codex.env, columns=110, rows=34) as t:
        t.see("Welcome to main")
        t.idle()
        name = "main"
        if tabs > 1:
            t.send("/resume side\r")
            t.see("Welcome to side", absent="Welcome to main")
            t.idle()
            name = "side"
        t.send("begin\r")
        t.see("Working")
        turn = "turn-" + name
        wait(lambda: any(x.get("method") == "turn/start" for x in codex.requests()))
        time.sleep(0.1)
        whole = dict(type="agentMessage", id="m", text="Every last word.")
        codex.raw(
            event("item/agentMessage/delta", threadId=name, turnId=turn, itemId="m", delta="Every last")
            + event("item/completed", threadId=name, turnId=turn, item=whole)
            + event(
                "turn/completed",
                threadId=name,
                turn=dict(id=turn, status="failed", error=dict(message="Out of credit")),
            )
            + b"\0"
        )
        s = t.see("Codex disconnected")
        assert "Every last word." in s and "Out of credit" in s, s
        assert s.index("Every last word.") < s.index("Out of credit") < s.index("Codex disconnected"), s
        leave(t)


def last_words_of_one_chat(binary, home):
    last_words(binary, home, 1)


def last_words_with_two_chats(binary, home):
    last_words(binary, home, 2)


TESTS = [
    esc_sends_now,
    stalled_reader,
    force_stop,
    quit_while_stalled,
    oversized_line,
    last_words_of_one_chat,
    last_words_with_two_chats,
]


def run(binary, test):
    with tempfile.TemporaryDirectory() as home:
        try:
            test(binary, Path(home).resolve())
            print(f"PASS  {test.__name__.replace('_', ' ')}", flush=True)
            return True
        except BaseException:  # noqa: BLE001 - every failure is printed
            print(f"FAIL  {test.__name__}\n{traceback.format_exc()}", flush=True)
            return False


if __name__ == "__main__":
    if sys.argv[1] == "app-server":
        peer()
        sys.exit()
    binary = str(Path(sys.argv[1]).resolve())
    chosen = [f for f in TESTS if len(sys.argv) < 3 or f.__name__ in sys.argv[2:]]
    sys.exit(not all([run(binary, f) for f in chosen]))

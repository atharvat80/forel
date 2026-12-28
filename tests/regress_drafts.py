#!/usr/bin/env python3
"""A draft sends what it shows, and a picture stays in its own conversation."""

import base64
import fcntl
import json
import re
import struct
import sys
import tempfile
import termios
import time
import traceback
import zlib
from pathlib import Path

from host import Terminal
from parity import Codex, leave

MARK = "\U0010eeee"


def png(color, w=80, h=40):
    raw = (b"\0" + bytes(color) * w) * h

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    head = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def inline(color, *size):
    return data(base64.b64encode(png(color, *size)).decode())


def data(body):
    return dict(type="image", url="data:image/png;base64," + body)


def turn(name, *content):
    return dict(
        id=name,
        status="completed",
        items=[
            dict(type="userMessage", id="u" + name, content=[dict(type="text", text="Ask " + name), *content]),
            dict(type="agentMessage", id="a" + name, text="Reply to " + name),
        ],
    )


def uploads(t):
    """The first pixel of every picture the terminal was given, by its ID."""
    found = {}
    raw = t.raw.decode("utf-8", "replace")
    for m in re.finditer(
        r"\x1b_Ga=t,f=100,i=(\d+),q=2,m=([01]);([^\x1b]*)\x1b\\((?:\x1b_Gq=2,m=[01];[^\x1b]*\x1b\\)*)", raw
    ):
        data = base64.b64decode(m[3] + "".join(re.findall(r"m=[01];([^\x1b]*)", m[4])))
        at, body = 8, b""
        while at < len(data):
            size = struct.unpack(">I", data[at : at + 4])[0]
            if data[at + 4 : at + 8] == b"IDAT":
                body += data[at + 8 : at + 8 + size]
            at += size + 12
        found[int(m[1])] = tuple(zlib.decompress(body)[1:4])
    return found


def graphics(codex):
    (codex.home / "prefs").write_text(
        json.dumps(dict(version=2, values=["spell=Off", "panes=Chat only", "pet=Off", "effects=Off"]))
    )
    env = dict(codex.env, TERM="xterm-ghostty", TERM_PROGRAM="ghostty", COLORTERM="truecolor")
    for name in ("NO_COLOR", "TMUX", "SSH_TTY", "SSH_CONNECTION"):
        env.pop(name, None)
    return env


def shown(t, since=0):
    """The ID of the last picture painted, which its cells carry as a color."""
    raw = t.raw[since:].decode("utf-8", "replace")
    at = raw.rfind(MARK)
    found = re.findall(r"38;2;(\d+);(\d+);(\d+)", raw[:at]) if at >= 0 else []
    return int(found[-1][0]) << 16 | int(found[-1][1]) << 8 | int(found[-1][2]) if found else 0


RED, BLUE = (250, 10, 10), (10, 10, 250)


def own_pictures(binary, home):
    threads = dict(a=dict(turns=[turn("one", inline(RED))]), b=dict(turns=[turn("two", inline(BLUE))]))
    codex = Codex(home, threads=threads)
    with Terminal([binary, "resume", "a"], graphics(codex), columns=100, rows=34, cell=(10, 20)) as t:
        t.see("Reply to one")
        t.until(lambda s: MARK in s)
        assert uploads(t)[shown(t)] == RED
        t.idle()
        at = len(t.raw)
        t.send("/resume b\r")
        t.see("Reply to two", absent="Reply to one")
        t.until(lambda s: MARK in s)
        assert uploads(t).get(shown(t, at)) == BLUE, (uploads(t), shown(t, at))
        t.idle()
        at = len(t.raw)
        t.send("/resume a\r")
        t.see("Reply to one", absent="Reply to two")
        t.until(lambda s: MARK in s)
        assert uploads(t).get(shown(t, at)) == RED and len(uploads(t)) == 2
        leave(t)


def broken_then_good(binary, home):
    broken = data(base64.b64encode(b"not a picture").decode())
    threads = dict(a=dict(turns=[turn("one", broken)]), b=dict(turns=[turn("two", inline(BLUE))]))
    codex = Codex(home, threads=threads)
    with Terminal([binary, "resume", "a"], graphics(codex), columns=100, rows=34, cell=(10, 20)) as t:
        t.see("Cannot read this image")
        t.idle()
        t.send("/resume b\r")
        t.see("Reply to two", absent="Cannot read this image")
        t.until(lambda s: MARK in s)
        assert uploads(t)[shown(t)] == BLUE
        leave(t)


def switch_while_loading(binary, home):
    threads = dict(a=dict(turns=[turn("one", inline(RED, 4000, 3000))]), b=dict(turns=[turn("two", inline(BLUE))]))
    codex = Codex(home, threads=threads)
    with Terminal([binary, "resume", "b"], graphics(codex), columns=100, rows=34, cell=(10, 20)) as t:
        t.until(lambda s: "Reply to two" in s and MARK in s)
        t.idle()
        t.send("/resume a\r")
        t.see("Loading…", absent="Reply to two")
        at = len(t.raw)
        t.send("/resume b\r")
        t.see("Reply to two", absent="Reply to one")
        t.until(lambda s: MARK in s)
        assert uploads(t)[shown(t, at)] == BLUE
        t.idle()
        at = len(t.raw)
        t.send("/resume a\r")
        t.see("Reply to one", absent="Reply to two")
        t.until(lambda s: MARK in s)
        assert uploads(t).get(shown(t, at)) == RED, (uploads(t), shown(t, at))
        leave(t)


def closed_tab(binary, home):
    threads = dict(a=dict(turns=[turn("one", inline(RED))]), b=dict(turns=[turn("two", inline(BLUE))]))
    codex = Codex(home, threads=threads)
    with Terminal([binary, "resume", "a"], graphics(codex), columns=100, rows=34, cell=(10, 20)) as t:
        t.until(lambda s: "Reply to one" in s and MARK in s)
        red = shown(t)
        t.idle()
        at = len(t.raw)
        t.send("/resume b\r")
        t.see("Reply to two", absent="Reply to one")
        t.until(lambda s: MARK in s)
        blue = shown(t, at)
        assert blue != red
        t.idle()
        at = len(t.raw)
        t.send("/close\r")
        t.see("Reply to one", absent="Reply to two")
        t.until(lambda s: f"\x1b_Ga=d,d=I,i={blue},".encode() in t.raw[at:])
        assert f"i={red},q=2".encode() not in t.raw[at:]
        leave(t)


def empty_then_good(binary, home):
    codex = Codex(home, threads=dict(a=dict(turns=[turn("one", data("")), turn("two", inline(BLUE))])))
    with Terminal([binary, "resume", "a"], graphics(codex), columns=100, rows=44, cell=(10, 20)) as t:
        start = time.monotonic()
        t.see("This image is empty")
        t.until(lambda s: MARK in s)
        assert uploads(t)[shown(t)] == BLUE
        assert time.monotonic() - start < 10
        leave(t)


def dropped_picture(binary, home):
    """What was dropped is what is sent, also when its file changes or goes away meanwhile."""
    codex = Codex(home)
    first, shot = png((200, 20, 20)), home / "shot one.png"
    for after in (lambda: shot.write_bytes(png((20, 20, 200))), shot.unlink):
        shot.write_bytes(first)
        before = len(codex.calls("turn/start"))
        with Terminal([binary], codex.env, columns=100, rows=34) as t:
            t.idle()
            t.send(f"\x1b[200~{str(shot).replace(' ', chr(92) + ' ')}\x1b[201~")
            t.see("shot one.png  ✕")
            after()
            t.send("Look\r")
            t.until(lambda s, n=before: len(codex.calls("turn/start")) > n)
            [sent] = [x["path"] for x in codex.calls("turn/start")[-1]["input"] if x["type"] == "localImage"]
            assert sent != str(shot) and sent.endswith("/shot one.png") and Path(sent).read_bytes() == first
            assert Path(sent).parent.stat().st_mode & 0o77 == 0
            codex.say("turn/completed", threadId="new1", turn=dict(id="live", status="completed"))
            t.idle()
            leave(t)


def deleted_paste(binary, home):
    codex = Codex(home)
    with Terminal([binary], codex.env, columns=100, rows=34) as t:
        t.idle()
        label = "[Pasted text, 1200 characters]"
        t.send("\x1b[200~" + "old " * 300 + "\x1b[201~")
        t.see(label)
        t.send("\x7f")
        t.see("Ask Codex", absent=label)
        t.send("see ")
        t.send("\x1b[200~" + "new " * 300 + "\x1b[201~")
        t.see("see [Pasted text")
        t.send(" not ")
        # Slower than a paste that arrives as keys.
        for c in label:
            t.send(c)
            time.sleep(0.02)
        t.see("not " + label)
        t.send("\r")
        t.until(lambda s: codex.calls("turn/start"))
        said = codex.calls("turn/start")[0]["input"][0]["text"]
        assert said == "see " + "new " * 300 + " not " + label, said
        codex.say("turn/completed", threadId="new1", turn=dict(id="live", status="completed"))
        t.idle()
        leave(t)


def unread(t):
    return struct.unpack("i", fcntl.ioctl(t.slave, termios.FIONREAD, bytes(4)))[0]


def pasted_keys(binary, home):
    """Without bracketed paste, a paste is keys that can stop anywhere and go on in the next read."""
    codex = Codex(home)
    with Terminal([binary], codex.env, columns=100, rows=34) as t:
        t.idle()
        for text, last in (("!touch ran\r", "touch ran"), ("fix the\rbug\r", "bug")):
            for at in range(1, len(text)):
                t.send(text[:at])
                # The rest arrives right after the app has read this much.
                while unread(t):
                    pass
                t.send(text[at:])
                t.see(last)
                # Long enough for an Enter that was held back.
                time.sleep(0.15)
                t.settle()
                assert not codex.calls("turn/start") and not codex.calls("thread/shellCommand"), at
                t.send("\x03")
                t.see("Ask Codex", absent=last)
        # Typed, the same keys work at once.
        for c in "!true":
            t.send(c)
            time.sleep(0.05)
        t.send("\r")
        t.until(lambda s: codex.calls("thread/shellCommand"))
        assert codex.calls("thread/shellCommand") == [dict(threadId="new1", command="true")]
        assert not codex.calls("turn/start") and not (Path.cwd() / "ran").exists()
        leave(t)


def shell_argument(binary, home):
    """A quoted `!command` on the command line runs as one, and the model never sees it."""
    threads = dict(main=dict(turns=[turn("one")]))
    for args in ([], ["resume", "main"], ["fork", "main"]):
        folder = home / "-".join(["run", *args])
        folder.mkdir()
        codex = Codex(folder, threads=threads)
        with Terminal([binary, *args, "!pwd"], codex.env, columns=100, rows=34) as t:
            t.until(lambda s, codex=codex: codex.calls("thread/shellCommand"))
            t.settle()
            assert [x["command"] for x in codex.calls("thread/shellCommand")] == ["pwd"]
            assert not codex.calls("turn/start")
            leave(t)


cases = [
    (pasted_keys, "a paste that arrives as keys neither sends nor runs anything"),
    (shell_argument, "a shell command from the command line runs as one"),
    (deleted_paste, "a deleted paste stays deleted when its label is typed"),
    (dropped_picture, "a dropped picture is sent as it was when it was dropped"),
    (own_pictures, "each conversation shows its own inline picture"),
    (broken_then_good, "a picture that fails to load does not fail another conversation’s"),
    (closed_tab, "closing a conversation gives its pictures back"),
    (empty_then_good, "an empty picture fails at once and does not hold up the next"),
    (switch_while_loading, "a picture that arrives after a switch stays where it belongs"),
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

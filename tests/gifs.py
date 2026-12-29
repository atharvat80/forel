"""Animated GIFs through a real terminal boundary."""

import json
import os
import re
import shutil
import struct
import sys
import tempfile
import time
from pathlib import Path

from host import Terminal

ROOT = Path(__file__).parent
ESC = "\x1b"
SENT = re.compile(r"\x1b_Ga=t,f=100,i=(\d+),")


def gif(w, h, delays, loops=0):
    """Solid frames of different colors. `delays` are hundredths of a second.

    Eight-bit codes with a clear code every hundred pixels need no dictionary.
    """
    palette = bytes(v for i in range(128) for v in (i * 2, 255 - i * 2, 90))
    out = b"GIF89a" + struct.pack("<HHBBB", w, h, 0xF6, 0, 0) + palette
    if loops is not None:
        out += b"\x21\xff\x0bNETSCAPE2.0\x03\x01" + struct.pack("<H", loops) + b"\0"
    for n, delay in enumerate(delays):
        pixels = bytes([(10 + 40 * n) % 128]) * (w * h)
        data = b"".join(b"\x80" + pixels[i : i + 100] for i in range(0, len(pixels), 100)) + b"\x81"
        out += b"\x21\xf9\x04\x04" + struct.pack("<H", delay) + b"\0\0"
        out += b"\x2c" + struct.pack("<HHHHB", 0, 0, w, h, 0) + b"\x07"
        out += b"".join(bytes([len(data[i : i + 255])]) + data[i : i + 255] for i in range(0, len(data), 255)) + b"\0"
    return out + b"\x3b"


def setup(home, picture, *settings):
    shutil.copyfile(ROOT / "fake_codex.py", home / "codex")
    (home / "codex").chmod(0o700)
    (home / "notes.txt").write_text("one\n")
    (home / "moving.gif").write_bytes(picture)
    env = dict(
        os.environ,
        PATH=f"{home}:/usr/bin:/bin",
        HOME=str(home),
        TMPDIR=str(home),
        TRANSCRIPT=str(home / "transcript"),
        FOREL_CONFIG=str(home / "settings"),
        TEST_REPO=str(home),
        TEST_IMAGE=str(home / "moving.gif"),
        TERM="xterm-ghostty",
        TERM_PROGRAM="ghostty",
        COLORTERM="truecolor",
    )
    for name in ("NO_COLOR", "TMUX", "SSH_TTY", "SSH_CONNECTION", "CODEX_HOME"):
        env.pop(name, None)
    values = ["spell=Off", "panes=Chat only", "pet=Off", *settings]
    (home / "settings").write_text(json.dumps(dict(version=2, values=values)))
    return env


def watch(t, seconds):
    """Everything written in this time."""
    start = len(t.raw)
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        t.drain(0.02)
    return t.raw[start:].decode("utf-8", "replace")


def sent(t):
    return [int(i) for i in SENT.findall(t.raw.decode("utf-8", "replace"))]


def shown(text):
    """The pictures that cells named, in the order they changed."""
    order = []
    for r, g, b in re.findall(r"38[;:]2[;:]+(\d+)[;:](\d+)[;:](\d+)(?=[;m])", text):
        i = int(r) << 16 | int(g) << 8 | int(b)
        if 0x010000 < i < 0x800000 and (not order or order[-1] != i):
            order.append(i)
    return order


def start(binary, env, **size):
    t = Terminal([binary], env, columns=100, rows=46, **size)
    t.idle(timeout=16)
    t.send("media\r")
    t.see("missing.txt")
    # Loaded, it shares a strip with the inline copy.
    t.see("▣ moving.gif")
    t.see("▣ image")
    t.idle()
    return t


def plays(binary, home):
    # The file and the inline copy each have three frames. A frame that asks
    # for 10 ms gets 100, so one round takes half a second.
    env = setup(home, gif(200, 120, [20, 1, 20]))
    with start(binary, env, cell=(10, 20)) as t:
        seen = shown(watch(t, 2.6))
        ids = sent(t)
        # The first frame is the picture itself. Each other frame goes once.
        assert len(ids) == len(set(ids)) == 6, ids
        assert set(seen) <= set(ids) and len(set(seen)) == 6, (seen, ids)
        # Each GIF's frames follow its picture.
        one = [i for i in seen if i in sorted(ids)[:3]]
        # Around five rounds of three frames, in order, and never faster.
        assert 9 <= len(one) <= 18, one
        assert all(a != b for a, b in zip(one, one[1:])), one
        first, second, third = sorted(set(one))
        assert "".join("abc"[(first, second, third).index(i)] for i in one).startswith(
            ("abcabc", "bcabca", "cabcab")
        ), one
        raw = t.raw.decode("utf-8", "replace")
        assert all(f"\x1b_Ga=p,U=1,i={i},p=1,c=20,r=6,q=2\x1b\\" in raw for i in ids), raw[-400:]

        # Nothing moves while the window is not in front.
        t.send("\x1b[O")
        watch(t, 0.4)
        assert shown(watch(t, 1.0)) == [], "moved without focus"
        t.send("\x1b[I")
        assert len(shown(watch(t, 1.2))) >= 3, "did not move again with focus"

        # The viewer plays the same frames in its own size.
        before = len(t.raw)
        x, y = next((x, y) for y, row in enumerate(t.grid) for x, c in enumerate(row) if c == "\U0010eeee")
        t.click(x, y)
        t.see("o Open")
        assert len(set(shown(watch(t, 1.2)))) >= 3
        t.send(ESC)
        t.see("Ask Codex", absent="o Open")
        assert SENT.findall(t.raw[before:].decode("utf-8", "replace")) == [], "a frame went twice"

        assert sorted(sent(t)) == sorted(ids)
        t.send("\x03\x03")


def rests(binary, home):
    # No loop count plays once and stops on the last frame.
    env = setup(home, gif(200, 120, [15, 15, 15], loops=None))
    with start(binary, env, cell=(10, 20)) as t:
        watch(t, 1.2)
        assert len(set(sent(t))) == 6
        assert shown(watch(t, 1.0)) == [], "kept moving after its only round"
        t.send("\x03\x03")


def still(binary, home, why, *settings, **changes):
    env = setup(home, gif(200, 120, [10, 10, 10]), *settings)
    env.update(changes)
    pixels = env["TERM"] == "xterm-ghostty"
    with start(binary, env, **(dict(cell=(10, 20)) if pixels else {})) as t:
        moved = watch(t, 1.2)
        if pixels:
            assert len(sent(t)) == 2, (why, sent(t))
            assert shown(moved) == [], why
        else:
            assert b"\x1b_G" not in t.raw, why
            t.see("▀▀▀▀▀▀▀▀")
            assert "▀" not in moved, why
        t.send("\x03\x03")


def too_long(binary, home):
    env = setup(home, gif(8, 8, [10] * 301))
    with Terminal([binary], env, columns=100, rows=46, cell=(10, 20)) as t:
        t.idle(timeout=16)
        t.send("media\r")
        t.see("▣ image")
        t.idle()
        y, row = next((y, row) for y, row in enumerate(t.screen().splitlines()) if "moving.gif" in row)
        t.click(row.index("moving.gif"), y)
        t.see("moving.gif  8×8  Too long to animate")
        t.send(ESC)
        t.see("Ask Codex", absent="o Open")
        watch(t, 0.8)
        assert len(sent(t)) == 2, sent(t)
        t.send("\x03\x03")


if __name__ == "__main__":
    app = os.path.abspath(sys.argv[1])
    for name, run in (
        ("frames go once, play in order and pause without focus", lambda h: plays(app, h)),
        ("a GIF without a loop count plays once", lambda h: rests(app, h)),
        ("effects off shows the first frame", lambda h: still(app, h, "effects off", "effects=Off")),
        (
            "colored blocks show the first frame",
            lambda h: still(app, h, "blocks", TERM="xterm-256color", TERM_PROGRAM="Apple_Terminal"),
        ),
        ("a GIF past the frame limit shows the first frame", lambda h: too_long(app, h)),
    ):
        with tempfile.TemporaryDirectory() as home:
            run(Path(home).resolve())
        print("PASS ", name)

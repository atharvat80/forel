#!/usr/bin/env python3
"""The waits in host.py must judge whole frames, and controls rather than prose."""

import sys
import time

from host import Terminal

# Two frames. Each is written in two pieces, as a slow pipe would.
CHILD = """
import os, sys, time
def put(text):
    os.write(1, text.encode())
time.sleep(0.05)
put("\\x1b[2J\\x1b[1;1Hold title\\x1b[2;1Hold body")
time.sleep(0.1)
for piece in %r:
    put(piece)
    time.sleep(0.004)
time.sleep(1)
"""
FRAME = "\x1b[1;1Hnew title\x1b[2;1Hnew body"


def whole_frames():
    for cut in range(1, len(FRAME), 3):
        child = CHILD % ([FRAME[:cut], FRAME[cut:]],)
        t = Terminal([sys.executable, "-c", child], columns=40, rows=4)
        try:
            screen = t.until(lambda s: "new title" in s)
            assert "new body" in screen, (cut, screen)
        finally:
            t.process.kill()
            t.process.wait()
    print("PASS  waits judge whole frames, wherever the output splits")


def last_words():
    child = "import os; os.write(1, b'\\x1b[1;1Hgoodbye')"
    t = Terminal([sys.executable, "-c", child], columns=40, rows=4)
    # The app is gone before anybody looks.
    t.process.wait()
    assert "goodbye" in t.until(lambda s: "goodbye" in s)
    began = time.monotonic()
    try:
        t.see("never")
    except AssertionError:
        assert time.monotonic() - began < 2, "a wait went on after the end"
    else:
        raise AssertionError("saw what was not there")
    print("PASS  waits see what the app wrote just before it ended")


def controls_only():
    footer = "  › Ask Codex or type / for commands\n\n  Settings    Code    gpt-5.4   Ctrl-P commands"
    prose = "  Session\n    Stopping the server left it Disconnected.\n    Connecting again was Waiting for you.\n    Stop here.\n\n"
    assert not Terminal.busy(prose + footer)
    for row in (
        "  ◐ Working  4s   Esc Stop",
        "  ◐ Stopping…  4s   Stopping",
        "  Working  2s   Ctrl-C Stop",
        "  ◐ Stopping…  9s   Force stop",
        "  Disconnected    /copy resume",
    ):
        assert Terminal.busy(prose + row + "\n\n" + footer), row
    assert Terminal.busy(prose + footer + "   Connecting")
    print("PASS  busy words count in the controls, not in the conversation")


whole_frames()
last_words()
controls_only()

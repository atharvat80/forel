"""Pictures for terminals that take them at the cursor, and through tmux."""

import base64
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from host import Terminal
from media import ESC, cells, script, setup, wait

BLOCK = "▀"


def blocks(t):
    return {(x, y) for y, row in enumerate(t.grid) for x, c in enumerate(row) if c == BLOCK}


def whole(t):
    """Every picture is painted, and nothing is painted where none belongs."""
    return blocks(t) and set(t.painted) == blocks(t)


def rest(t):
    """Waits until the pictures are whole and stay so, since one may still be decoding."""
    good = 0
    end = time.monotonic() + 6
    while good < 8:
        t.drain()
        good = good + 1 if whole(t) else 0
        assert time.monotonic() < end, (len(blocks(t)), len(t.painted), t.screen())


def start(home, **changes):
    env, _ = setup(home)
    env["TMPDIR"] = str(home)
    env.update(dict(dict(TERM="xterm-256color"), **changes))
    return env


def fake_tmux(home, body):
    """macOS checks a new program when it first runs, which can take longer than Forel waits."""
    script(home / "tmux", body)
    with tempfile.TemporaryDirectory() as other:
        subprocess.run([home / "tmux"], env=dict(os.environ, HOME=other), capture_output=True, timeout=30, check=False)


def sent(t):
    return len(re.findall(rb"\x1b\]1337;File=|\x1bP0;1;0q", t.raw))


def walk(t, kind):
    """Opens, covers, scrolls and resizes pictures, and looks at the cells each time."""
    t.send("media\r")
    t.see("missing.txt")
    t.idle()
    rest(t)
    assert len(t.painted) == 2 * 20 * 6, len(t.painted)
    assert not cells(t) and b"\x1b_Ga=t" not in t.raw and b"\x1b_Ga=p" not in t.raw
    assert all(kind in seq for seq in t.painted.values())

    # Typing beside a picture sends none again.
    count = sent(t)
    for c in "some words":
        t.send(c)
        t.drain()
    t.see("some words")
    assert sent(t) == count and whole(t)
    t.send("\x15")

    # A dialog over them, and back.
    t.send("\x10")
    t.see("Esc")
    wait(lambda: set(t.painted) <= blocks(t), t)
    t.send(ESC)
    t.idle()
    rest(t)

    # The viewer.
    x, y = min(t.painted)
    t.click(x, y)
    t.see("o Open")
    rest(t)
    assert len(t.painted) > 240
    t.send(ESC)
    t.see("Ask Codex", absent="o Open")
    rest(t)

    # Scrolling cuts them off at the edge. What is left is whole.
    for _ in range(3):
        t.send("media\r")
        t.idle()
    partial = False
    for _ in range(14):
        t.send("\x1b[<64;30;15M")
        t.settle()
        assert set(t.painted) <= blocks(t), t.screen()
        wait(lambda: set(t.painted) == blocks(t), t)
        partial |= len(t.painted) % 120 != 0
    assert partial
    # Some sizes leave the pictures in place, and the last is no change at all.
    for columns, rows in ((80, 30), (100, 46), (101, 46), (101, 45), (101, 45)):
        t.resize(columns, rows)
        t.idle()
        rest(t)
    t.send("\x03\x03")


def iterm(binary, home):
    with Terminal([binary], start(home, TERM_PROGRAM="iTerm.app"), columns=100, rows=46, cell=(10, 20)) as t:
        t.idle(timeout=16)
        walk(t, "\x1b]1337;File=")
        for data in re.findall(rb"doNotMoveCursor=1:([^\x07]+)\x07", t.raw):
            assert base64.b64decode(data).startswith(b"\x89PNG")


def sixel(binary, home):
    with Terminal([binary], start(home, TERM="foot", TERM_PROGRAM=""), columns=100, rows=46, cell=(10, 20)) as t:
        t.idle(timeout=16)
        # It also shows each frame at once, which lets rows scroll in hardware.
        t.send("\x1b[?62;4;22c\x1b[?2026;2$y")
        walk(t, "\x1bP0;1;0q")


def pets(binary, home):
    """A pet moves without the pictures and the text around it being sent again."""
    env = start(home, TERM_PROGRAM="WezTerm")
    settings = home / "settings"
    settings.write_text(settings.read_text().replace("pet=Off", "pet=Null Signal"))
    with Terminal([binary], env, columns=100, rows=46, cell=(10, 20)) as t:
        t.see("What are we building?", timeout=16)
        wait(lambda: len(t.painted) == 20 * 8, t)
        rest(t)
        # It waves first, one frame after another.
        wait(lambda: sent(t) > 4, t, 8)
        t.send("media\r")
        # On its way to the composer it leaves nothing behind.
        t.see("missing.txt")
        wait(lambda: len(t.painted) == 2 * 20 * 6 + 8 * 4, t, 8)
        rest(t)
        photo = t.painted[min(t.painted, key=lambda at: (at[1], at[0]))]
        photos = t.raw.count(photo.encode())
        before = sent(t)
        wait(lambda: sent(t) > before + 1, t, 8)
        assert photos and t.raw.count(photo.encode()) == photos
        t.send("/pets off\r")
        wait(lambda: len(t.painted) == 2 * 20 * 6, t)
        rest(t)
        t.send("\x03\x03")


def unsized(binary, home):
    """Without the size of a cell, Sixel would not fit its place."""
    with Terminal([binary], start(home, TERM="foot", TERM_PROGRAM=""), columns=100, rows=46) as t:
        t.idle(timeout=16)
        t.send("\x1b[?62;4;22c")
        t.send("media\r")
        t.see("missing.txt")
        t.see(BLOCK * 8)
        assert not sent(t)
        t.send("\x03\x03")


def diagram(binary, home):
    if sys.platform != "darwin":
        return
    with Terminal([binary], start(home, TERM_PROGRAM="WezTerm"), columns=100, rows=46, cell=(10, 20)) as t:
        t.idle(timeout=16)
        t.send("chart flowchart LR;A[Read] --> B[Write];B --> C[Check]\r")
        wait(lambda: whole(t), t, 8)
        t.idle()
        rest(t)
        x, y = min(t.painted)
        t.click(x, y)
        t.see("+/- Zoom")
        rest(t)
        t.send("+++")
        t.see("Pan")
        for key in ("\x1b[B", "\x1b[C", "\x1b[C", "-"):
            t.send(key)
            t.settle()
            assert set(t.painted) <= blocks(t)
            rest(t)
        t.send(ESC)
        t.see("Ask Codex", absent="Zoom")
        rest(t)
        t.send("\x03\x03")


def chosen(binary, home):
    """The setting wins over what the terminal is known for."""
    env = start(home, TERM_PROGRAM="iTerm.app")
    settings = home / "settings"
    settings.write_text(settings.read_text().replace('"pet=Off"', '"pet=Off", "imageMethod=Blocks"'))
    with Terminal([binary], env, columns=100, rows=46, cell=(10, 20)) as t:
        t.idle()
        t.send("media\r")
        t.see("missing.txt")
        t.see(BLOCK * 8)
        t.idle()
        assert not sent(t) and b"\x1b_Ga=t" not in t.raw
        t.send("\x03\x03")


def tmux(binary, home):
    env = start(home, TERM="tmux-256color", TERM_PROGRAM="tmux", TMUX="/nowhere,1,0", TMUX_PANE="%3")
    said = home / "said"
    fake_tmux(home, 'echo "$@" >> "$HOME/asked"; cat "$HOME/said"\n')
    said.write_text("3.4|off|256,RGB|xterm-ghostty ghostty 1.2.0\n")
    with Terminal([binary], env, columns=100, rows=46, cell=(10, 20)) as t:
        t.idle(timeout=16)
        t.send("media\r")
        t.see("missing.txt")
        t.see(BLOCK * 8)
        assert not cells(t) and b"a=t,f=100" not in t.raw
        # A busy machine can take longer than Forel waits, and then it asks again.
        asked = home / "asked"
        wait(lambda: asked.exists() and "-t %3" in asked.read_text(), t, 8)
        # Turned on meanwhile. Coming back to the window is enough.
        said.write_text("3.4|on|256,RGB|xterm-ghostty ghostty 1.2.0\n")
        t.send("\x1b[O")
        time.sleep(0.1)
        t.send("\x1b[I")
        wait(lambda: len(cells(t)) == 2 * 20 * 6, t)
        t.idle()
        raw = t.raw.decode("utf-8", "replace")
        first = re.findall(r"\x1bPtmux;\x1b\x1b_Ga=t,f=100,i=(\d+),q=2,m=[01];iVBOR", raw)
        assert len(first) == 2, first
        assert not re.search(r"(?<!\x1b)\x1b_Ga=[tp]", raw), "a command without its envelope"
        # And so it is after another window was in front, even between two frames.
        t.send("\x1b[O\x1b[I")
        wait(lambda: len(re.findall(rb"\x1b\x1b_Ga=t,f=100", t.raw)) == 4, t)
        t.send("\x03\x03")
    # Each goes by its ID, which only this pane uses.
    assert all(int(i) >> 24 == 4 for i in first), first
    assert all(f"a=d,d=I,i={i},q=2".encode() in t.raw for i in first) and b"d=A" not in t.raw


def silent(binary, home):
    """tmux that is slow at first is asked again."""
    env = start(home, TERM="tmux-256color", TERM_PROGRAM="tmux", TMUX="/nowhere,1,0", TMUX_PANE="%3")
    fake_tmux(home, '[ -e "$HOME/late" ] || { touch "$HOME/late"; exit 1; }; echo "3.4|on|RGB|xterm-kitty"\n')
    with Terminal([binary], env, columns=100, rows=46, cell=(10, 20)) as t:
        t.idle(timeout=16)
        t.send("media\r")
        t.see("missing.txt")
        wait(lambda: len(cells(t)) == 2 * 20 * 6, t, 8)
        t.send("\x03\x03")


def answered(binary, home):
    """Names and features that arrive one by one, as over SSH."""
    for answers, want in (
        (("\x1bP>|Rio 0.5.27\x1b\\", "\x1b[?62;4;22c"), b"\x1b_Ga=t"),
        (("\x1bP>|WezTerm 20240203-110809\x1b\\", "\x1b[?65;4;6c"), b"\x1b]1337;File="),
        (("\x1bP>|Konsole 24.08.1\x1b\\", "\x1b[?62;1;4c"), b""),
    ):
        env = start(home, TERM_PROGRAM="", SSH_TTY="/dev/ttys009")
        with Terminal([binary], env, columns=100, rows=46, cell=(10, 20)) as t:
            t.idle(timeout=16)
            for answer in answers:
                t.send(answer)
                time.sleep(0.1)
                t.drain()
            t.send("media\r")
            t.see("missing.txt")
            if want:
                wait(lambda want=want: want in t.raw, t)
            else:
                t.see(BLOCK * 8)
                t.idle()
            others = {b"\x1b_Ga=t", b"\x1b]1337;File=", b"\x1bP0;1;0q"} - {want}
            assert not any(other in t.raw for other in others), answers
            t.send("\x03\x03")


if __name__ == "__main__":
    app = os.path.abspath(sys.argv[1])
    for name, run in (
        ("iTerm2 pictures, covered, scrolled and resized", iterm),
        ("Sixel pictures, covered, scrolled and resized", sixel),
        ("a painted pet that moves", pets),
        ("colored cells where the size of a cell is unknown", unsized),
        ("a painted diagram and its viewer", diagram),
        ("the method from the settings", chosen),
        ("Kitty pictures through tmux", tmux),
        ("tmux that answers late", silent),
        ("terminals known by their answers", answered),
    ):
        if len(sys.argv) > 2 and sys.argv[2] not in run.__name__:
            continue
        with tempfile.TemporaryDirectory() as home:
            run(app, Path(home).resolve())
        print("PASS ", name)

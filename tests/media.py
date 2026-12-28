"""Links, inline images and dropped files through a real terminal boundary."""

import base64
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import zlib
from pathlib import Path

from host import Terminal

ROOT = Path(__file__).parent
MARK = "\U0010eeee"
ESC = "\x1b"


def png(w, h):
    raw = b"".join(b"\0" + bytes(v for x in range(w) for v in (x * 255 // w, y * 255 // h, 120, 255)) for y in range(h))
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def solid_webp(w, h):
    # Lossless VP8L. Skip transforms, color cache and meta codes, then
    # supply a single literal for each of green, red, blue, alpha, distance.
    bits = sum((5 | value << 3) << (3 + 11 * i) for i, value in enumerate([163, 98, 222, 255, 0]))
    data = b"\x2f" + struct.pack("<IQ", (w - 1) | ((h - 1) << 14), bits)
    chunk = b"VP8L" + struct.pack("<I", len(data)) + data + b"\0"
    return b"RIFF" + struct.pack("<I", len(chunk) + 4) + b"WEBP" + chunk


def wait(check, t, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        t.drain()
        if check():
            return
    raise AssertionError(t.screen())


def cells(t):
    return [(x, y) for y, row in enumerate(t.grid) for x, c in enumerate(row) if c == MARK]


def find(t, text):
    for y, row in enumerate(t.screen().splitlines()):
        if text in row:
            return row.index(text), y
    raise AssertionError(f"Missing {text!r}\n{t.screen()}")


def script(path, body):
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(0o700)


def setup(home):
    shutil.copyfile(ROOT / "fake_codex.py", home / "codex")
    (home / "codex").chmod(0o700)
    (home / "notes.txt").write_text("one\ntwo\nthree\n")
    (home / "picture one.png").write_bytes(png(400, 240))
    (home / "fake.png").write_text("not an image")
    for name in ("pbcopy", "wl-copy"):
        script(home / name, 'cat > "$HOME/copied"\n')
    log = home / "opened"
    for name in ("open", "xdg-open", "code"):
        script(home / name, f'printf "%s|" {name} "$@" >> "$OPENED"; echo >> "$OPENED"\n')
    env = dict(
        os.environ,
        PATH=f"{home}:/usr/bin:/bin",
        HOME=str(home),
        TRANSCRIPT=str(home / "transcript"),
        FOREL_CONFIG=str(home / "settings"),
        TEST_REPO=str(home),
        TEST_IMAGE=str(home / "picture one.png"),
        OPENED=str(log),
        VISUAL="code",
        TERM="xterm-ghostty",
        TERM_PROGRAM="ghostty",
        COLORTERM="truecolor",
    )
    script(home / "curl", "exit 1\n")
    for name in ("NO_COLOR", "TMUX", "SSH_TTY", "SSH_CONNECTION", "CODEX_HOME"):
        env.pop(name, None)
    (home / "settings").write_text(json.dumps(dict(version=2, values=["spell=Off", "panes=Chat only", "pet=Off"])))
    return env, log


def opened(log, t, count):
    wait(lambda: log.exists() and len(log.read_text().splitlines()) >= count, t)
    return log.read_text().splitlines()


def ghostty(binary, home):
    env, log = setup(home)
    env["TMPDIR"] = str(home)
    with Terminal([binary], env, columns=100, rows=46, cell=(10, 20)) as t:
        t.idle(timeout=16)
        t.send("media\r")
        t.see("missing.txt")
        t.idle()
        wait(lambda: len(set(y for _, y in cells(t))) >= 24, t)
        raw = t.raw.decode("utf-8", "replace")
        sent = re.findall(r"\x1b_Ga=t,f=100,i=(\d+),q=2,m=[01];iVBOR", raw)
        assert len(sent) == len(set(sent)) == 2, sent
        # 400 by 240 pixels fill 40 by 12 cells, and never more.
        assert all(f"\x1b_Ga=p,U=1,i={i},p=1,c=40,r=12,q=2\x1b\\" in raw for i in sent)
        assert max(x for x, _ in cells(t)) - min(x for x, _ in cells(t)) == 39
        assert "picture one.png  400×240" in t.screen()
        assert "[image]" not in t.screen()

        x, y = cells(t)[0]
        t.click(x, y)
        t.see("o Open")
        assert cells(t)
        t.send("\x1b[C")
        t.see("image  400×240")
        t.send(ESC)
        t.see("Ask Codex", absent="o Open")
        # The viewer reuses the picture. Nothing is sent twice.
        assert t.raw.decode("utf-8", "replace").count("a=t,f=100") == 2

        assert "\x1b]8;;https://example.com/page" in raw or "https://example.com/page\x1b\\" in raw
        assert "notes.txt\x1b\\" not in raw, "file links must not reach the terminal"
        x, y = find(t, "the site")
        t.send(f"\x1b[<35;{x + 2};{y + 1}M")
        t.see("https://example.com/page")
        t.click(x + 1, y)
        assert opened(log, t, 1)[0].split("|")[1] == "https://example.com/page"
        x, y = find(t, "notes.txt:3")
        t.click(x + 1, y)
        # A file opens in the preview first. The editor is one key away.
        t.see("Open in editor")
        t.send("e")
        assert opened(log, t, 2)[1] == f"code|--goto|{home}/notes.txt:3|"
        t.send("\x1b")
        t.see("Ask Codex", absent="Open in editor")
        # A path that is not there is plain text, and a drag selects instead.
        x, y = find(t, "missing.txt:9")
        t.click(x + 1, y)
        x, y = find(t, "the site")
        t.send(f"\x1b[<0;{x + 1};{y + 1}M\x1b[<32;{x + 5};{y + 1}M\x1b[<0;{x + 5};{y + 1}m")
        t.see("Copied")
        time.sleep(0.2)
        assert len(log.read_text().splitlines()) == 2

        # Terminals escape a dropped path for the shell.
        t.send(f"\x1b[200~{home}/picture\\ one.png\x1b[201~")
        t.see(".png  ✕")
        copies = list(home.glob("forel-image.*"))
        assert len(copies) == 1, copies
        t.send(f"\x1b[200~{home}/picture\\ one.png {home}/fake.png\x1b[201~")
        t.see("fake.png")
        assert list(home.glob("forel-image.*")) == copies
        assert (home / "picture one.png").exists()
        t.send("\x15")
        t.resize(80, 40)
        t.see(".png  ✕")
        t.send("\x03")
        t.see("Ask Codex", absent=".png  ✕")
        t.send("\x03\x03")
    assert "\x1b_Ga=d,d=A,q=2\x1b\\" in t.raw.decode("utf-8", "replace")


def fallback(binary, home, **changes):
    env, _ = setup(home)
    env.update(TERM="xterm-256color", TERM_PROGRAM="Apple_Terminal")
    env.update(changes)
    with Terminal([binary], env, columns=100, rows=46) as t:
        t.idle()
        t.send("media\r")
        t.see("missing.txt")
        t.see("picture one.png")
        t.idle()
        if "NO_COLOR" in changes:
            for _ in range(10):
                t.drain()
            assert "▀▀▀▀" not in t.screen()
        else:
            t.see("▀▀▀▀▀▀▀▀")
        assert b"\x1b_G" not in t.raw and not cells(t)
        t.send("\x03\x03")


def pet_ids(t):
    return set(int(i) for i in re.findall(r"\x1b_Ga=t,f=100,i=(\d+)", t.raw.decode("utf-8", "replace")))


def pet_sizing(binary, home):
    env, _ = setup(home)
    env["CODEX_HOME"] = str(home / "codex home")
    (home / "settings").write_text(
        json.dumps(dict(version=2, values=["spell=Off", "panes=Chat only", "pet=Null Signal", "effects=Off"]))
    )
    first = 0x800000 + 7 * 4096
    with Terminal([binary], env, columns=80, rows=24, cell=(8, 16)) as t:
        t.idle()
        for cw, ch in [(8, 16), (10, 20), (12, 24), (14, 30)]:
            if cw != 8:
                t.raw = b""
                t.cell = cw, ch
                t.resize(80, 24)
            wait(lambda: first in pet_ids(t) and len(cells(t)) == 32, t)
            assert min(x for x, _ in cells(t)) == 1
            # The first Kitty chunk contains the PNG header even for a large frame.
            match = re.search(rf"\x1b_Ga=t,f=100,i={first},q=2,m=[01];([^\x1b]+)".encode(), t.raw)
            data = base64.b64decode(match[1])
            assert struct.unpack(">II", data[16:24]) == (8 * cw, 4 * ch)
            assert data[25] == 6  # RGBA
            assert f"i={first},p=1,c=8,r=4,q=2".encode() in t.raw
        t.send("one\x1b\rtwo")
        t.see("two", absent="Ask Codex")
        assert len(cells(t)) == 32
        t.send("\x03")
        # A resize can overtake the key, and clearing the draft moves the pet.
        t.see("Ask Codex", absent="two")
        t.resize(100, 40)
        wait(lambda: first + 128 in pet_ids(t) and len(cells(t)) == 160, t)
        x, y = cells(t)[0]
        t.click(x, y)
        t.see("Null Signal")
        t.send(ESC)
        t.see("Ask Codex", absent="Pets    ")
        t.send("\x03\x03")
    assert not (Path(env["CODEX_HOME"]) / "cache" / "tui-pets").exists()


def pets(binary, home):
    env, _ = setup(home)
    first = 0x800000
    folder = home / ".codex" / "pets" / "mochi"
    folder.mkdir(parents=True)
    (folder / "pet.json").write_text(
        json.dumps(dict(id="mochi", displayName="Mochi", description="A soft cat", spritesheetPath="sheet.png"))
    )
    (folder / "sheet.png").write_bytes(png(1536, 1872))
    bad = home / ".codex" / "pets" / "outside"
    bad.mkdir()
    (bad / "pet.json").write_text(json.dumps(dict(displayName="Outside", spritesheetPath="../mochi/sheet.png")))
    (home / "settings").write_text(json.dumps(dict(version=2, values=["spell=Off", "panes=Chat only", "pet=Dewey"])))
    with Terminal([binary], env, columns=100, rows=40, cell=(14, 30)) as t:
        t.idle()
        # An empty chat shows the large picture in the middle, 20 by 8 cells.
        wait(lambda: len(cells(t)) == 160, t)
        assert first + 4096 + 128 in pet_ids(t)
        left = min(x for x, _ in cells(t))
        assert left == 40 and max(x for x, _ in cells(t)) == 59
        assert find(t, "What are we building?")[1] > max(y for _, y in cells(t))
        # The first blink uploads its frame, later blinks reuse it.
        wait(lambda: first + 4097 + 128 in pet_ids(t), t)
        t.send("/pets null-signal\r")
        wait(lambda: first + 7 * 4096 + 128 in pet_ids(t), t)
        t.resize(80, 24)
        wait(lambda: len(cells(t)) == 32 and first + 7 * 4096 in pet_ids(t), t)
        t.send("one\x1b\rtwo")
        t.see("two", absent="Ask Codex")
        assert len(cells(t)) == 32
        t.send("\x03")
        t.resize(100, 40)
        t.send("/pets dewey\r")
        wait(lambda: len(cells(t)) == 160, t)
        t.send("/pets\r")
        t.see("Dewey")
        wait(lambda: len(cells(t)) == 160, t)
        t.send("mochi")
        t.see("A soft cat")
        wait(lambda: any(first + 11 * 4096 <= i < first + 12 * 4096 for i in pet_ids(t)), t, 10)
        t.send("\r")
        t.see("Ask Codex", absent="A soft cat")
        wait(lambda: len(cells(t)) == 160, t)
        t.send("/pets outside\r")
        t.see("Usage")
        t.send("\x15\x03\x03")
    assert "pet=custom:mochi" in json.loads((home / "settings").read_text())["values"]


def bundled_pets(binary, home):
    """A relocated build can select and draw all eleven pets offline."""
    env, _ = setup(home)
    app = home / "installed"
    app.mkdir()
    shutil.copy2(binary, app / "forel")
    packs = app / "forel-pets"
    shutil.copytree(Path(binary).with_name("forel-pets"), packs)
    names = ["codex", "dewey", "fireball", "rocky", "seedy", "stacky", "bsod", "null-signal", "boba", "luma", "poppy"]
    assert {p.name for p in packs.iterdir()} == {f"{name}.webp" for name in names}
    # Start with a choice saved before the three custom sheets joined the catalog.
    (home / "settings").write_text(json.dumps(dict(version=3, values=["panes=Chat only", "pet=custom:luma"])))
    with Terminal([str(app / "forel")], env, columns=100, rows=40, cell=(14, 30)) as t:
        t.idle()
        wait(lambda: 0x800000 + 9 * 4096 + 128 in pet_ids(t), t)
        for i, name in enumerate(names):
            t.raw = b""
            t.send(f"/pets {name}\r")
            first = 0x800000 + i * 4096 + 128
            wait(lambda start=first: any(start <= frame < start + 72 for frame in pet_ids(t)) and cells(t), t, 15)
        t.send("\x03\x03")
    assert "pet=Poppy" in json.loads((home / "settings").read_text())["values"]
    # The saved choice survives restart, and an import with that ID wins.
    imported = home / ".codex" / "pets" / "poppy"
    imported.mkdir(parents=True)
    (imported / "pet.json").write_text(json.dumps(dict(displayName="My Poppy")))
    shutil.copyfile(packs / "poppy.webp", imported / "spritesheet.webp")
    with Terminal([str(app / "forel")], env, columns=100, rows=40, cell=(14, 30)) as t:
        t.idle()
        wait(lambda: 0x800000 + 11 * 4096 in pet_ids(t) and cells(t), t, 15)
        t.send("/pets\r")
        t.see("My Poppy")
        t.send("\r")
        t.see("Ask Codex", absent="My Poppy")
        t.send("\x03\x03")

    def worker(name):
        return subprocess.run([app / "forel", "--bundled-pet-worker", name], env=env, capture_output=True, check=False)

    # The worker should deliver distinct tap, blink, thinking and prop frames.
    for name in names:
        title = {"bsod": "BSOD", "null-signal": "Null Signal"}.get(name, name.title())
        frames = json.loads(worker(title).stdout)
        for motion in ([56, 58, 62, 12], [6, 7, 4, 5], [28, 29, 30, 31], [48, 49, 50, 51], [64, 65, 66, 67, 68]):
            images = {frames[i] for i in motion}
            assert "" not in images and len(images) == len(motion), (name, motion)

    assert worker("../Codex").returncode and worker("Tabby").returncode
    for bad in (solid_webp(24, 24), b"not an image", b"x" * (4 * 1024 * 1024 + 1)):
        (packs / "dewey.webp").write_bytes(bad)
        assert worker("Dewey").returncode
    (packs / "dewey.webp").unlink()
    assert worker("Dewey").returncode


def extras(binary, home):
    """The link picker, desktop notifications, tab progress and a copied image."""
    env, log = setup(home)
    env["TMPDIR"] = str(home)
    # Run from a folder where a stand-in helper answers for the clipboard.
    app = home / "app"
    app.mkdir()
    shutil.copy2(binary, app / "forel")
    owned = home / "forel-images" / "pasted-test.png"
    owned.parent.mkdir(mode=0o700, exist_ok=True)
    shutil.copyfile(home / "picture one.png", owned)
    script(app / "forel-spell", f'[ "$1" = --clipboard-image ] && printf "owned\\t%s\\n" "{owned}"\n')
    for name in ("pbpaste", "wl-paste"):
        script(home / name, "exit 0\n")
    (home / "settings").write_text(
        json.dumps(dict(version=2, values=["spell=Off", "panes=Chat only", "pet=Off", "notify=Desktop", "when=Always"]))
    )
    with Terminal([str(app / "forel")], env, columns=100, rows=40, cell=(10, 20)) as t:
        t.idle(timeout=16)
        t.send("media\r")
        t.see("missing.txt")
        t.idle()
        wait(lambda: b"Codex finished" in t.raw, t)
        assert b"\x1b]777;notify;Forel" in t.raw and b"\x07" not in t.raw.split(b"Codex finished")[-1][:4]
        # A healthy turn never moves the bar at the top of the window.
        assert b"\x1b]9;4;" not in t.raw
        t.send("/links\r")
        t.see("Links    1 / 3")
        screen = t.see("Ctrl-Y Copy")
        assert (
            "notes.txt:3" in screen
            and "  picture one.png" in screen
            and "the site   https://example.com/page" in screen
        ), screen
        t.send("site\r")
        assert opened(log, t, 1)[0].split("|")[1] == "https://example.com/page"
        t.send("\x18l")
        t.see("Links    1 / 3")
        t.send("notes\x12")
        line = opened(log, t, 2)[1]
        assert line == (f"open|-R|{home}/notes.txt|" if sys.platform == "darwin" else f"xdg-open|{home}|"), line
        if sys.platform == "darwin":
            copies = set(home.glob("forel-image.*"))
            t.send("\x16")
            t.see(".png  ✕")
            wait(lambda: cells(t), t)
            assert owned.exists() and set(home.glob("forel-image.*")) == copies
            # A file URL from the clipboard still needs a private snapshot.
            script(app / "forel-spell", f'[ "$1" = --clipboard-image ] && echo "{home}/picture one.png"\n')
            t.send("\x16")
            wait(lambda: len(set(home.glob("forel-image.*")) - copies) == 1, t)
            assert (home / "picture one.png").exists()
        t.send("\x03\x03\x03")
    for name, program in (("xterm-256color", "Apple_Terminal"), ("rxvt-unicode-256color", "")):
        with Terminal([str(app / "forel")], dict(env, TERM=name, TERM_PROGRAM=program), columns=100, rows=40) as t:
            t.idle()
            t.send("media\r")
            t.see("missing.txt")
            t.idle()
            # No desktop support means the bell, and no progress codes at all.
            assert b"\x1b]777" not in t.raw and b"\x1b]9;" not in t.raw and "● Forel".encode() in t.raw, name
            t.send("\x03\x03")


if __name__ == "__main__":
    app = os.path.abspath(sys.argv[1])
    for name, run in (
        ("Kitty placeholders, viewer, links and drops", lambda h: ghostty(app, h)),
        ("bundled pet sizing and placement", lambda h: pet_sizing(app, h)),
        ("detailed and custom pets", lambda h: pets(app, h)),
        ("bundled pets in an offline installation", lambda h: bundled_pets(app, h)),
        ("link picker, notifications, progress and copied images", lambda h: extras(app, h)),
        ("cell fallback", lambda h: fallback(app, h, COLORTERM="truecolor")),
        ("captions with NO_COLOR", lambda h: fallback(app, h, NO_COLOR="1")),
    ):
        with tempfile.TemporaryDirectory() as home:
            run(Path(home).resolve())
        print("PASS ", name)

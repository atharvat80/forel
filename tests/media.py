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
        wait(lambda: len(cells(t)) == 2 * 20 * 6, t)
        raw = t.raw.decode("utf-8", "replace")
        sent = re.findall(r"\x1b_Ga=t,f=100,i=(\d+),q=2,m=[01];iVBOR", raw)
        assert len(sent) == len(set(sent)) == 2, sent
        # Both share six rows, in the shape of 400 by 240 pixels.
        assert all(f"\x1b_Ga=p,U=1,i={i},p=1,c=20,r=6,q=2\x1b\\" in raw for i in sent)
        assert max(x for x, _ in cells(t)) - min(x for x, _ in cells(t)) == 41
        assert "picture one.png" in t.screen()
        assert "[image]" not in t.screen()

        x, y = cells(t)[0]
        t.click(x, y)
        t.see("o Open")
        t.see("picture one.png  400×240")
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


def drawings(t):
    """The pixels of every picture sent so far, by its number."""
    raw = t.raw.decode("utf-8", "replace")
    found = {}
    for number, data in re.findall(r"\x1b_Ga=t,f=100,i=(\d+),q=2,m=[01];([^\x1b]+)\x1b\\", raw):
        found[number] = struct.unpack(">II", base64.b64decode(data)[16:24])
    return found


def rsvg(output, end, source):
    """Stands in for librsvg's tool where there is no sips: any picture in the size that was asked for."""
    assert output.startswith("--output=") and end == "--"
    size = re.search(r'width="(\d+)" height="(\d+)"', Path(source).read_text())
    Path(output.removeprefix("--output=")).write_bytes(png(*map(int, size.groups())))


def fake_rsvg(home):
    tool = home / "rsvg-convert"
    tool.write_text(
        f"#!{sys.executable}\nimport sys\nsys.path.insert(0, {str(ROOT)!r})\nimport media\nmedia.rsvg(*sys.argv[1:])\n"
    )
    tool.chmod(0o700)


def diagrams(binary, home):
    env, _ = setup(home)
    env["TMPDIR"] = str(home)
    if sys.platform != "darwin":
        if not shutil.which("rsvg-convert", path=env["PATH"]):
            with Terminal([binary], env, columns=100, rows=46, cell=(10, 20)) as t:
                t.idle(timeout=16)
                t.send("chart flowchart LR;A[Read] --> B[Write]\r")
                t.see("A[Read] --> B[Write]")
                t.idle()
                assert not cells(t)
                t.send("\x03\x03")
        fake_rsvg(home)
    with Terminal([binary], env, columns=100, rows=46, cell=(10, 20)) as t:
        t.idle(timeout=16)
        tall = ";".join(f"N{i}[Step {i}] --> N{i + 1}[Step {i + 1}]" for i in range(30))
        # Text that arrives this fast counts as pasted, and so does an Enter right after it.
        t.send(f"chart flowchart TD;{tall}")
        t.see("Pasted")
        time.sleep(0.5)
        t.send("\r")
        wait(lambda: cells(t), t)
        t.idle()
        # Thirty steps take the rows of any other picture.
        assert len(set(y for _, y in cells(t))) == 12, t.screen()
        assert "N3[Step 3]" not in t.screen().split("Mermaid")[1]
        inline = drawings(t)
        assert len(inline) == 1 and all(h == 240 for _, h in inline.values()), inline

        x, y = cells(t)[0]
        t.click(x, y)
        t.see("+/- Zoom", absent="Pan")
        # The viewer gets a sharper one of its own.
        wait(lambda: len(drawings(t)) == 2, t)
        assert max(h for _, h in drawings(t).values()) > 2000, drawings(t)
        fit = len(cells(t))
        t.send("+++")
        t.see("Pan")
        wait(lambda: len(cells(t)) > fit, t)
        t.send("s")
        t.see("N3[Step 3]")
        t.send("c")
        wait(lambda: (home / "copied").exists() and "N29[Step 29]" in (home / "copied").read_text(), t)
        t.send(ESC)
        t.see("Ask Codex", absent="Zoom")
        wait(lambda: "a=d,d=I" in t.raw.decode("utf-8", "replace"), t)

        # The buttons above it switch this one in place, and long source folds.
        x, y = find(t, "Source")
        t.click(x + 1, y)
        t.see("Show all 31 lines", absent=MARK)
        x, y = find(t, "Show all")
        t.click(x + 1, y)
        t.see("N29[Step 29]")
        t.send("chart erDiagram;A ||--o{ B : has\r")
        t.see("No preview for erDiagram")
        t.see("A ||--o{ B : has")
        t.idle()
        assert not list(home.glob("forel-drawing*"))
        t.send("\x03\x03")


def interrupted(binary, home):
    """Quitting while a diagram is drawn leaves none of its files."""
    env, _ = setup(home)
    if sys.platform != "darwin":
        fake_rsvg(home)
    env["TMPDIR"] = str(home)
    chart = ";".join(f"N{i}[Step {i}] --> N{i + 1}[Step {i + 1}]" for i in range(150))
    caught = 0
    for _ in range(3):
        with Terminal([binary], env, columns=100, rows=46, cell=(10, 20)) as t:
            t.idle(timeout=16)
            t.send(f"chart flowchart TD;{chart}")
            t.see("Pasted")
            time.sleep(0.5)
            t.send("\r")
            end = time.monotonic() + 5
            while not list(home.glob("forel-drawing*")) and time.monotonic() < end:
                t.drain(0.001)
            t.send("\x03\x03")
            caught += not cells(t)
            t.process.wait(5)
        # The tool may still have been writing when its folder went.
        time.sleep(0.3)
        assert not list(home.glob("forel-drawing*")), list(home.glob("forel-drawing*/*"))
    assert caught, "every drawing was done before the app quit"


def strips(binary, home):
    env, _ = setup(home)
    env["TMPDIR"] = str(home)
    for i in range(6):
        (home / f"shot{i}.png").write_bytes(png(320 + 10 * i, 200))
    with Terminal([binary], env, columns=100, rows=46, cell=(10, 20)) as t:
        t.idle(timeout=16)
        t.send("echo " + " ".join(f"![shot{i}]({home}/shot{i}.png)" for i in range(6)))
        t.see("Pasted")
        time.sleep(0.5)
        t.send("\r")
        # Only what is on screen goes to the terminal.
        wait(lambda: len(drawings(t)) == 3, t)
        t.idle()
        rows = set(y for _, y in cells(t))
        assert len(rows) == 6, t.screen()
        t.see("+3 more")
        assert "▣ shot0" in t.screen() and "▣ shot5" not in t.screen(), t.screen()
        x, y = find(t, "more")
        t.click(x + 1, y)
        t.see("shot3  350×200")
        t.see("o Open")
        t.send(ESC)
        t.see("Ask Codex", absent="o Open")
        t.send("\x03\x03")


def growing(binary, home):
    """A picture that joined a strip and also stands alone shows whole in both."""
    env, _ = setup(home)
    env["TMPDIR"] = str(home)
    (home / "picture two.png").write_bytes(png(400, 240))
    # Wide enough to be larger alone than in a strip.
    (home / "picture one.png").write_bytes(png(1000, 200))
    with Terminal([binary], env, columns=100, rows=46, cell=(10, 20)) as t:
        t.idle(timeout=16)
        t.send("growing\r")
        t.see("That was all")
        t.see("▣ Again  1000×200")
        wait(lambda: len(cells(t)) == 24 * 3 + 20 * 6 + 60 * 6, t)
        t.idle()
        raw = t.raw.decode("utf-8", "replace")
        # The terminal goes by the last size it was told for each picture.
        sizes = dict(re.findall(r"a=p,U=1,i=(\d+),p=1,(c=\d+,r=\d+),q=2", raw))
        assert sorted(sizes.values()) == ["c=20,r=6", "c=24,r=3", "c=60,r=6"], sizes
        # The viewer covers both, and what it covers is left alone.
        x, y = find(t, "Again")
        t.click(x, y)
        t.see("o Open")
        t.send(ESC)
        t.see("Ask Codex", absent="o Open")
        t.idle()
        assert len(drawings(t)) == 3, drawings(t).keys()
        t.send("\x03\x03")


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
        ("diagrams, their viewer and their source", lambda h: diagrams(app, h)),
        ("quitting in the middle of a drawing", lambda h: interrupted(app, h)),
        ("several pictures in one strip", lambda h: strips(app, h)),
        ("one picture at two sizes", lambda h: growing(app, h)),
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

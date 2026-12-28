#!/usr/bin/env python3
"""Plans can be read while they are written, and saved ones survive the file and other windows."""

import fcntl
import json
import sys
import tempfile
import time
import traceback
from pathlib import Path

from host import Terminal
from parity import TALK, Codex, leave, rewind

KEEPS = "stays as it is"


def book(**fields):
    return json.dumps(dict(dict(version=3, planning=False, revisions=[], comments=[]), **fields))


def resume(binary, codex, **size):
    return Terminal([binary, "resume", "main"], codex.env, **dict(dict(columns=120, rows=34), **size))


def settle(t):
    """Long enough for a save, and for one that should not happen."""
    t.idle()
    return pause(t)


def pause(t):
    time.sleep(0.5)
    t.drain()
    return t.screen()


def unreadable_notes(binary, home):
    """A review file that cannot be used is never replaced."""
    codex = Codex(home, threads=dict(main=dict(turns=TALK)))
    path = home / "prefs.plan-main"
    future = json.dumps(dict(version=99, notes=["from a newer version"]))
    for raw in [future, book()[:-9], book()]:
        denied = raw == book()
        path.write_text(raw)
        path.chmod(0 if denied else 0o600)
        with resume(binary, codex) as t:
            t.see("Reply to Third")
            t.see(KEEPS)
            settle(t)
            t.send("\x1b[Z")
            t.see("Plan")
            settle(t)
            t.see(KEEPS)
            leave(t)
        path.chmod(0o600)
        assert path.read_text() == raw, path.read_text()


def recovered_notes(binary, home):
    """Ctrl-R looks at the file again, and uses it unless it would drop newer notes."""
    codex = Codex(home, threads=dict(main=dict(turns=TALK)))
    path = home / "prefs.plan-main"
    path.write_text("{")
    with resume(binary, codex) as t:
        t.see(KEEPS)
        path.write_text(book(planning=True))
        t.send("\x12")
        t.see("Describe your plan", absent=KEEPS)
        path.write_text("{")
        leave(t)
    with resume(binary, codex) as t:
        t.see(KEEPS)
        path.unlink()
        t.send("\x1b[Z")
        t.see("Plan", absent=KEEPS)
        settle(t)
        assert json.loads(path.read_text())["planning"]
        leave(t)


PATCH = dict(
    type="fileChange",
    id="patch",
    status="completed",
    changes=[dict(path="a.ts", kind=dict(type="update"), diff="@@ -1 +1 @@\n-old value\n+new value")],
)
CODE_NOTE = dict(key="diff/three", path="a.ts", side="new", position=1, quote="+new value", body="Explain this")


def interrupted_comment(binary, home):
    """A comment is free again after a restart, whatever was saved while it was on its way."""
    talk = TALK[:2] + [dict(TALK[2], items=TALK[2]["items"] + [PATCH])]
    codex = Codex(home, threads=dict(main=dict(turns=talk)))
    path = home / "prefs.plan-main"
    path.write_text(book(comments=[CODE_NOTE]))
    with resume(binary, codex) as t:
        t.see("Changed 1 file")
        t.idle()
        t.send("/comments\r")
        t.see("1 selected")
        t.send("p")
        t.see("Discuss in Plan mode")
        t.send("\r")
        t.until(lambda s: codex.calls("turn/start"))
        t.see("Working")
        # Switching to Plan mode saved the file in the middle of the request.
        t.until(lambda s: json.loads(path.read_text())["planning"])
        assert not json.loads(path.read_text())["comments"][0].get("sent")
        leave(t)
    path.write_text(book(comments=[dict(CODE_NOTE, sent=True)]))
    with resume(binary, codex) as t:
        t.see("Changed 1 file")
        t.idle()
        t.send("/comments\r")
        t.see("1 selected")
        t.send("e")
        t.see("↵ Save")
        t.send("\x1b")
        t.see("1 selected", absent="↵ Save")
        t.send("\x1b")
        t.idle()
        leave(t)


def unreadable_settings(binary, home):
    codex = Codex(home, threads=dict(main=dict(turns=TALK)))
    path = home / "prefs"
    saved = json.dumps(dict(version=3, values=["theme=Paper", "notify=Off"]))
    future = json.dumps(dict(version=4, values=["theme=Paper"], more=dict(a=1)))
    for raw in [future, saved[:-12], saved]:
        denied = raw == saved
        path.write_text(raw)
        path.chmod(0 if denied else 0o600)
        with resume(binary, codex) as t:
            t.see("Reply to Third")
            t.see(KEEPS)
            t.send("/theme\r")
            t.see("Midnight")
            t.send("\x1b[B\r")
            settle(t)
            t.see(KEEPS)
            leave(t)
        path.chmod(0o600)
        assert path.read_text() == raw, path.read_text()


def saved(path):
    return json.loads(path.read_text())


def two_windows(binary, home):
    """Neither window drops what the other saved. The mode alone is no conflict."""
    talk = TALK[:2] + [dict(TALK[2], items=TALK[2]["items"] + [PATCH])]
    codex = Codex(home, threads=dict(main=dict(turns=talk)))
    path = home / "prefs.plan-main"
    copy = home / "prefs.plan-main.conflict-1"
    path.write_text(book(comments=[CODE_NOTE]))
    with resume(binary, codex) as a, resume(binary, codex) as b, resume(binary, codex) as c:
        for t in [a, b, c]:
            t.see("Changed 1 file")
            t.idle()
        for t in [a, b]:
            t.send("/comments\r")
            t.see("1 selected")
        # Both save at once. One of them waits for the other, and then notices.
        with open(home / "prefs.plan-main.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            a.send("r")
            b.send(" ")
            time.sleep(0.1)
        a.until(lambda s: copy.exists())
        shown = {t: quiet(t) for t in [a, b]}
        first, second = path.read_text(), copy.read_text()
        edits = [(n["resolved"], n["checked"]) for n in (saved(p)["comments"][0] for p in [path, copy])]
        assert sorted(edits) == [(False, False), (True, False)], edits
        loser = next(t for t in [a, b] if "prefs.plan-main.conflict-1" in shown[t])
        winner = b if loser is a else a
        assert "conflict" not in shown[winner]
        # Resolving a comment also clears its checkbox, so these are one edit of each window.
        # The loser goes on in its own copy, and the winner in the file.
        loser.send("\x1b[Z")
        loser.until(lambda s: saved(copy)["planning"])
        assert path.read_text() == first and copy.read_text() != second
        # A third window that changed only its mode adds that to the newer notes.
        c.send("\x1b[Z")
        c.until(lambda s: saved(path)["planning"])
        assert saved(path)["comments"] == json.loads(first)["comments"]
        settle(c)
        assert not (home / "prefs.plan-main.conflict-2").exists() and "conflict" not in c.screen()
        for t in [a, b, c]:
            leave(t)
    assert not list(home.glob("*.lock"))


def quiet(t):
    t.send("\x1b")
    return settle(t)


def resolve(t, path):
    t.idle()
    t.send("/comments\r")
    t.see("1 selected")
    t.send("r")
    t.until(lambda s: saved(path)["comments"][0].get("resolved"))
    t.send("\x1b")


def reread_notes(binary, home):
    """Reading a conversation again is no reason for a window to part with its own notes."""
    threads = dict(main=dict(turns=TALK[:2] + [dict(TALK[2], items=TALK[2]["items"] + [PATCH])]))
    path = home / "prefs.plan-main"
    failed = {"thread/revert": dict(code=-32603, message="could not reload")}
    for elsewhere in [True, False]:
        codex = Codex(home, threads=threads, errors=failed)
        path.write_text(book(comments=[CODE_NOTE]))
        with resume(binary, codex) as t:
            t.see("Changed 1 file")
            t.idle()
            if elsewhere:
                codex.say("thread/reverted", threadId="main")
                t.see("removed in another window")
            else:
                rewind(t)
                t.see("Nothing was removed")
            settle(t)
            resolve(t, path)
            settle(t)
            assert not list(home.glob("*.conflict-*")), t.screen()
            leave(t)
        (home / "say").unlink(missing_ok=True)


def other_mode(binary, home):
    """A mode chosen in another window is no change of the notes."""
    talk = TALK[:2] + [dict(TALK[2], items=TALK[2]["items"] + [PATCH])]
    codex = Codex(home, threads=dict(main=dict(turns=talk)))
    path = home / "prefs.plan-main"
    path.write_text(book(comments=[CODE_NOTE]))
    with resume(binary, codex) as a, resume(binary, codex) as b:
        for t in [a, b]:
            t.see("Changed 1 file")
            t.idle()
        a.send("\x1b[Z")
        a.until(lambda s: saved(path)["planning"])
        resolve(b, path)
        settle(b)
        assert not list(home.glob("*.conflict-*")), b.screen()
        # Now its notes did change, so this window keeps its own.
        a.send("/comments\r")
        a.see("1 selected")
        a.send(" ")
        a.until(lambda s: list(home.glob("*.conflict-1")))
        assert saved(path)["comments"][0]["resolved"]
        a.send("\x1b")
        for t in [a, b]:
            leave(t)


def refused_copy(binary, home):
    """The other notes stay when a copy beside them could not be made at first."""
    plan = dict(type="plan", id="p", text="# Working proposal\n\n- Read code")
    talk = TALK[:2] + [dict(TALK[2], items=TALK[2]["items"] + [plan])]
    codex = Codex(home, threads=dict(main=dict(turns=talk)))
    path = home / "prefs.plan-main"
    path.write_text("{")
    with resume(binary, codex) as t:
        t.see("Working proposal")
        t.idle()
        t.send("\x18p")
        t.see("a Implement")
        t.send("cMine 5512\r")
        t.see("f Comments 1")
        pause(t)
        theirs = book(comments=[CODE_NOTE])
        path.write_text(theirs)
        home.chmod(0o500)
        try:
            t.send("\x12")
            pause(t)
        finally:
            home.chmod(0o700)
        for _ in range(2):
            t.send("\x12")
            pause(t)
        assert path.read_text() == theirs, path.read_text()
        assert "Mine 5512" in (home / "prefs.plan-main.conflict-1").read_text()
        leave(t)


def held_lock(binary, home):
    codex = Codex(home, threads=dict(main=dict(turns=TALK)))
    path = home / "prefs.plan-main"
    path.write_text(book())
    before = path.read_text()
    with resume(binary, codex) as t:
        t.see("Reply to Third")
        t.idle()
        with open(home / "prefs.plan-main.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            t.send("\x1b[Z")
            t.see("Unsaved    Ctrl-R Retry")
            assert path.read_text() == before
        t.send("\x12")
        t.see("Describe your plan", absent="Unsaved")
        assert saved(path)["planning"]
        leave(t)


def two_settings(binary, home):
    codex = Codex(home, threads=dict(main=dict(turns=TALK)))
    path = home / "prefs"
    path.write_text(json.dumps(dict(version=3, values=["theme=Paper", "notify=Off", "later=Kept"])))

    def theme(t, name):
        t.send("/theme\r")
        t.see("Midnight")
        t.send(name)
        t.idle()
        t.send("\r")
        settle(t)

    def has(*values):
        end = time.monotonic() + 3
        while time.monotonic() < end and not set(values) <= set(saved(path)["values"]):
            # A window whose output nobody reads stops.
            for t in (a, b):
                t.drain()
        assert set(values) <= set(saved(path)["values"]), (values, saved(path))

    with resume(binary, codex) as a, resume(binary, codex) as b:
        for t in (a, b):
            t.see("Reply to Third")
        theme(a, "Midnight")
        has("theme=Midnight")
        # The other window still shows Paper, and changes something else.
        b.send("/vim\r")
        has("theme=Midnight", "vim=On", "notify=Off", "later=Kept")
        theme(b, "Monokai")
        has("theme=Monokai", "vim=On")
        theme(a, "Paper")
        has("theme=Paper", "vim=On")
        for t in (a, b):
            assert "another window" not in t.screen() and "Unsaved" not in t.screen()
        leave(a)
        leave(b)
    assert not list(home.glob("prefs.conflict*")), list(home.iterdir())


def steps(first, last):
    return "".join(f"- Step {i}\n" for i in range(first, last))


def write_plan(codex, text, done=False):
    if done:
        codex.say("item/completed", threadId="main", turnId="live", item=dict(type="plan", id="p", text=text))
    else:
        codex.say("item/plan/delta", threadId="main", turnId="live", itemId="p", delta=text)


def click_on(t, text):
    screen = t.see(text)
    y = next(i for i, row in enumerate(screen.split("\n")) if text in row)
    t.click(screen.split("\n")[y].index(text) + 1, y)


def growing_plan(binary, home):
    """Read full plan opens a draft, which grows into the finished plan on the same page."""
    # On its own page, and beside the conversation.
    for columns in [100, 180]:
        for complete in [True, False]:
            folder = home / f"{columns}-{complete}"
            folder.mkdir()
            read_along(binary, folder, columns, complete)


def read_along(binary, home, columns, complete):
    codex = Codex(home, threads=dict(main=dict(turns=TALK)))
    with resume(binary, codex, columns=columns) as t:
        t.see("Reply to Third")
        t.idle()
        t.send("\x1b[Z")
        t.see("Describe your plan")
        t.send("Plan it\r")
        t.until(lambda s: codex.calls("turn/start"))
        codex.say("turn/started", threadId="main", turn=dict(id="live", status="inProgress"))
        codex.say("item/started", threadId="main", turnId="live", item=dict(type="plan", id="p", text=""))
        write_plan(codex, steps(1, 50))
        t.see("Drafting…")
        click_on(t, "Read full plan")
        t.see("Back")
        t.see("1 / 49", absent="Plan unavailable")
        assert "Implement" not in t.screen(), t.screen()
        # The place stays while the page grows, and nothing starts the work.
        write_plan(codex, steps(50, 60))
        t.see("1 / 59")
        t.send("a")
        t.see("Codex is still writing this plan")
        t.send("\x1b[F")
        t.see("59 / 59")
        write_plan(codex, steps(60, 80))
        t.see("79 / 79")
        t.see("Step 79")
        t.send("\x1b[H")
        t.see("1 / 79")
        if not complete:
            codex.say("turn/completed", threadId="main", turn=dict(id="live", status="interrupted"))
            t.see("Incomplete")
            assert "Implement" not in t.screen(), t.screen()
            t.send("q")
            t.see("Read full plan", absent="Back")
            leave(t)
            return
        write_plan(codex, steps(1, 90) + "- The end", done=True)
        codex.say("turn/completed", threadId="main", turn=dict(id="live", status="completed"))
        t.see("Proposal 1", absent="Drafting…")
        t.see("1 / 90")
        t.see("Implement")
        # Its new end was never on screen, so the chat still asks to read it.
        t.send("q")
        screen = t.see("Plan ready", absent="Back")
        assert " Implement " not in screen and "Read full plan" in screen, screen
        t.send("\x18p")
        t.see("1 / 90")
        t.send("\x1b[F")
        t.see("The end")
        t.see("90 / 90")
        t.send("q")
        t.see(" Implement ", absent="Back")
        assert len(codex.calls("turn/start")) == 1
        leave(t)


cases = [
    (growing_plan, "a long plan can be read while Codex writes it"),
    (unreadable_notes, "a review file that can't be read is never replaced"),
    (recovered_notes, "a repaired or removed review file is used again"),
    (interrupted_comment, "comments are free again after an interruption and a restart"),
    (unreadable_settings, "settings that can't be read are never replaced"),
    (two_windows, "two windows with the same notes keep both versions"),
    (reread_notes, "a conversation that is read again keeps its notes in their file"),
    (other_mode, "a mode chosen in another window is no conflict"),
    (refused_copy, "notes of another window survive a copy that fails at first"),
    (held_lock, "a save that has to wait too long can be tried again"),
    (two_settings, "two windows share one settings file, and the last change of a setting counts"),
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

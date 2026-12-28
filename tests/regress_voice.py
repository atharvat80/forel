#!/usr/bin/env python3
"""The microphone is never open when there is reason to think it is closed.
Uses the stand-in helper of voice.py. No microphone, sound or network."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from host import Terminal
from voice import F8, F9, F9_UP, ROOT, Call, wait

TAP = F9 + F9_UP
FRAMEWORKS = ["-framework", "CoreGraphics", "-framework", "CoreFoundation"]
MAC = sys.platform == "darwin"


def muted(call):
    """What the helper was told about the microphone, in order."""
    return [m["controls"]["microphoneMuted"] for m in call.heard("setAudioControls")]


def held(call):
    return call.log.read_text().splitlines().count("held")


def hold(t, call, kind):
    """The helper keeps the next request of this kind until told otherwise."""
    before = held(call)
    call.set("hold", kind)
    if kind == "inspectAudio":
        wait(t, lambda: held(call) > before)


def rest(t, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        t.drain()


def alive(call):
    try:
        os.kill(int(Path(f"{call.log}.pid").read_text()), 0)
        return True
    except ProcessLookupError:
        return False


def muting(app, home):
    call = Call(home)
    with Terminal([app], call.env, columns=100, rows=36) as t:
        t.idle()
        t.send(F8)
        t.see("Listening")
        # First the helper is busy with the meter, then with the mute itself.
        hold(t, call, "inspectAudio")
        t.send(TAP)
        assert "Muted" not in t.see("Muting…")
        assert muted(call) == [False]
        call.set("hold", "setAudioControls")
        wait(t, lambda: muted(call) == [False, True])
        rest(t, 0.2)
        assert "Muting…" in t.screen() and "Muted" not in t.screen(), t.screen()
        call.set("hold", "")
        t.see("Muted")
        # Opened and closed again before the helper could answer.
        call.set("hold", "setAudioControls")
        t.send(TAP)
        wait(t, lambda: muted(call)[2:] == [False])
        t.send(TAP)
        t.see("Muting…")
        call.set("hold", "")
        t.see("Muted")
        assert muted(call)[2:] == [False, True]
        t.send("\x03\x03")


def changed_mind(app, home):
    call = Call(home)
    with Terminal([app], call.env, columns=100, rows=36) as t:
        t.idle()
        t.send(F8)
        t.see("Listening")
        # Mute and unmute while the helper is busy. Neither has to be sent.
        hold(t, call, "inspectAudio")
        t.send(TAP)
        t.see("Muting…")
        t.send(TAP)
        t.see("Listening")
        call.set("hold", "")
        # The same once the mute is on its way.
        call.set("hold", "setAudioControls")
        t.send(TAP)
        wait(t, lambda: muted(call) == [False, True])
        t.send(TAP)
        t.see("Listening")
        call.set("hold", "")
        wait(t, lambda: muted(call) == [False, True, False])
        # The deadline of the mute that was taken back no longer counts.
        rest(t, 2.4)
        assert "Listening" in t.screen() and alive(call), t.screen()
        t.send("\x03\x03")


def listing(app, home):
    """A list of devices for Settings does not hold up a mute."""
    call = Call(home)
    with Terminal([app], call.env, columns=100, rows=36) as t:
        t.idle()
        t.send(F8)
        t.see("Listening")
        t.send("/voice settings\r")
        t.see("Ivy")
        call.set("hold", "listDevices")
        t.send("\x1b[B\r")
        wait(t, lambda: "listDevices" in call.heard())
        t.send(TAP)
        rest(t, 0.2)
        assert muted(call) == [False]
        call.set("hold", "")
        t.see("AirPods")
        order = [k for k in call.heard() if k in ("listDevices", "setAudioControls")]
        assert order == ["setAudioControls", "listDevices", "setAudioControls", "listDevices", "listDevices"], order
        assert muted(call) == [False, True]
        t.send("\x11")


def unconfirmed(app, home):
    call = Call(home)
    with Terminal([app], call.env, columns=120, rows=36) as t:
        t.idle()
        for kind in ("inspectAudio", "setAudioControls"):
            t.send(F8)
            t.see("Listening")
            hold(t, call, kind)
            start = time.monotonic()
            t.send(TAP)
            t.see("Muting…")
            wait(t, lambda: not alive(call))
            took = time.monotonic() - start
            assert 1.5 < took < 3.5, took
            screen = t.until(lambda s: "Muting…" not in s and "Ending" not in s)
            assert "did not confirm that it was muted" in screen and "Muted" not in screen, screen
            call.set("hold", "")
        t.send("\x03\x03")


def stopping(app, home):
    """A call that is over still says so while the helper has the microphone."""
    call = Call(home)
    with Terminal([app], call.env, columns=120, rows=36) as t:
        t.idle()
        t.send(F8)
        t.see("Listening")
        hold(t, call, "inspectAudio")
        start = time.monotonic()
        t.send(F8)
        wait(t, lambda: len(call.rpc("thread/realtime/stop")) == 1)
        rest(t, 0.5)
        t.see("Ending voice…")
        assert alive(call)
        t.until(lambda s: "Ending voice…" not in s)
        assert not alive(call) and time.monotonic() - start < 3.5
        t.send("\x03\x03")


def talking(app, home):
    call = Call(home, voiceStart="Muted")
    with Terminal([app], call.env, columns=100, rows=30) as t:
        t.idle()
        t.send(F8 + "\x1b[19;1:3~")
        t.see("F9 Unmute")
        wait(t, lambda: muted(call) == [True])
        # Shift goes down while F9 is held, and F9 comes up first.
        t.send(F9)
        wait(t, lambda: muted(call) == [True, False])
        rest(t, 0.4)
        t.send("\x1b[20;2:2~")
        t.send("\x1b[20;2:3~")
        wait(t, lambda: muted(call) == [True, False, True])
        # The window goes away before and after a press counts as held.
        for pause in (0.05, 0.5):
            count = len(muted(call))
            t.send(F9)
            wait(t, lambda n=count: muted(call)[n:] == [False])
            rest(t, pause)
            t.send("\x1b[O")
            wait(t, lambda n=count: muted(call)[n:] == [False, True])
            t.send("\x1b[I" + F9_UP)
        t.send(TAP)
        t.see("Listening")
        wait(t, lambda: not muted(call)[-1])
        for pause in (0.05, 0.5):
            count = len(muted(call))
            t.send(F9)
            wait(t, lambda n=count: muted(call)[n:] == [True])
            rest(t, pause)
            t.send("\x1b[O")
            rest(t, 0.4)
            t.send("\x1b[I" + F9_UP)
            rest(t, 0.4)
            assert muted(call)[count:] == [True] and "Muted" in t.screen(), muted(call)
            t.send(TAP)
            wait(t, lambda n=count: muted(call)[n:] == [True, False])
        t.send("\x03\x03")


def lock_guard(app, home):
    if not MAC:
        return
    guard = home / "guard"
    build = ["cc", "-Wall", "-Wextra", "-Werror", str(ROOT / "guard_test.c"), *FRAMEWORKS, "-o"]
    # What macOS could say about the lock, one answer at a time.
    subprocess.run([*build, str(home / "classify")], check=True)
    result = subprocess.run([str(home / "classify")], check=False, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout
    # The guard itself, where the system will not report the end of the helper.
    subprocess.run([*build, str(guard), "-DLOCK_FILE", "-Wno-unused"], check=True)
    lock = home / "lock"
    env = dict(os.environ, LOCK_FILE=str(lock))
    for state, why in (("locked", "sessionLocked"), ("unknown", "lockUnknown")):
        # The delay before a password is needed counts as open.
        lock.write_text("grace")
        p = subprocess.Popen(
            [str(guard), "/bin/sh", "-c", "echo $$; exec sleep 60"],
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        )
        child = int(p.stdout.readline())
        try:
            time.sleep(0.6)
            assert p.poll() is None
            (home / "next").write_text(state)
            (home / "next").rename(lock)
            p.wait(3)
            output = p.stdout.read()
            assert json.loads(output[4:])["type"] == why and len(output) == 4 + int.from_bytes(output[:4], "big")
            try:
                os.kill(child, 0)
                raise AssertionError("the helper outlived the lock")
            except ProcessLookupError:
                pass
        finally:
            if p.poll() is None:
                os.kill(child, 9)
                p.kill()
                p.wait()
            p.stdin.close()
            p.stdout.close()
    lock.write_text("no")
    assert subprocess.run([str(guard), "/bin/sh", "-c", "exit 7"], check=False, env=env, timeout=5).returncode == 7


def installed(app, home):
    """A folder with only the files that `make shipped` lists can hold a call."""
    listed = subprocess.run(
        ["make", "-s", "shipped"], cwd=ROOT.parent, check=True, capture_output=True, text=True
    ).stdout.split()
    built, folder = Path(sys.argv[1]).resolve(), home / "installed"
    folder.mkdir()
    for name in listed:
        source = built if name == "forel" else built.with_name(name)
        (shutil.copytree if source.is_dir() else shutil.copy)(source, folder / name)
        assert source.is_dir() or os.access(folder / name, os.X_OK), name
    # docs/development.md names the same files.
    text = (ROOT.parent / "docs" / "development.md").read_text()
    paragraph = next(p for p in text.split("\n\n") if "`make shipped`" in p)
    named = set(re.findall(r"`(forel[a-z-]*)`", paragraph))
    assert named == set(listed) if MAC else named >= set(listed), (named, listed)
    if MAC:
        # The same guard, except that the lock of this computer does not decide.
        shutil.copy(Path(app).with_name("forel-guard"), folder / "forel-guard")
    call = Call(home)
    with Terminal([str(folder / "forel")], call.env, columns=120, rows=30) as t:
        t.idle()
        t.send(F8)
        t.see("Listening")
        t.send(F8)
        t.until(lambda s: "Listening" not in s and "Ending" not in s)
        if MAC:
            (folder / "forel-guard").unlink()
            t.send(F8)
            t.see("Voice could not run forel-guard")
            assert call.heard().count("hello") == 1
        t.send("\x03\x03")


def run(check, app):
    with tempfile.TemporaryDirectory() as home:
        check(app, Path(home).resolve())


if __name__ == "__main__":
    checks = (muting, changed_mind, listing, unconfirmed, stopping, talking, lock_guard, installed)
    only = sys.argv[2:]
    with tempfile.TemporaryDirectory() as beside:
        app = shutil.copy(Path(sys.argv[1]).resolve(), beside)
        if MAC:
            guard = ROOT.parent / "packages/terminal/macos/guard.c"
            subprocess.run(["cc", "-DLOCK_FILE", str(guard), *FRAMEWORKS, "-o", beside + "/forel-guard"], check=True)
        with ThreadPoolExecutor(3) as pool:
            failed = False
            for check, result in [(c, pool.submit(run, c, app)) for c in checks if not only or c.__name__ in only]:
                problem = result.exception()
                print("PASS " if problem is None else "FAIL ", check.__name__)
                if problem is not None:
                    failed = True
                    traceback.print_exception(type(problem), problem, problem.__traceback__)
    sys.exit(failed)

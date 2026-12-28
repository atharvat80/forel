"""Voice conversations with a stand-in helper. No microphone, sound or network."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from host import Terminal

ROOT = Path(__file__).parent
F8, F9, F9_UP = "\x1b[19~", "\x1b[20~", "\x1b[20;1:3~"


class Call:
    def __init__(self, home, helper=True, **settings):
        self.home, self.log, self.wire = home, home / "voice", home / "transcript"
        shutil.copyfile(ROOT / "fake_codex.py", home / "codex")
        (home / "codex").chmod(0o700)
        if helper:
            voice = home / ".codex/packages/standalone/current/codex-resources/voice"
            (voice / "bin").mkdir(parents=True)
            (voice / "lib").mkdir()
            (voice / "lib/libgstreamer-1.0.0.dylib").touch()
            shutil.copyfile(ROOT / "fake_voice.py", voice / "bin/codex-voice-host")
            (voice / "bin/codex-voice-host").chmod(0o700)
        values = dict(dict(spell="Off", panes="Chat only", pet="Off"), **settings)
        (home / "settings").write_text(json.dumps(dict(version=3, values=[f"{k}={v}" for k, v in values.items()])))
        self.env = dict(
            os.environ,
            PATH=f"{home}:/usr/bin:/bin",
            HOME=str(home),
            TRANSCRIPT=str(self.wire),
            FOREL_CONFIG=str(home / "settings"),
            TEST_REPO=str(home),
            VOICE_LOG=str(self.log),
            TERM="xterm-ghostty",
            TERM_PROGRAM="ghostty",
            COLORTERM="truecolor",
        )
        for name in ("NO_COLOR", "TMUX", "SSH_TTY", "SSH_CONNECTION", "CODEX_HOME", "XDG_RUNTIME_DIR", "XDG_DATA_HOME"):
            self.env.pop(name, None)
        # Off a Mac the same file answers for logind.
        self.env.update(LOCK_FILE=str(home / "lock"), XDG_SESSION_ID="1")
        (home / "loginctl").write_text(
            '#!/bin/sh\ncase $(cat "$LOCK_FILE" 2>/dev/null) in locked) echo yes ;; unknown) ;; *) echo no ;; esac\n'
        )
        (home / "loginctl").chmod(0o700)

    def heard(self, kind=None):
        """What the helper was asked, in order."""
        lines = self.log.read_text().splitlines() if self.log.exists() else []
        assert "overlap" not in lines, lines
        asked = [json.loads(x) for x in lines if x.startswith("[")]
        return [m for k, m in asked if k == kind] if kind else [k for k, _ in asked]

    def rpc(self, method):
        return [m["params"] for m in map(json.loads, self.wire.read_text().splitlines()) if m.get("method") == method]

    def say(self, method, **params):
        with open(f"{self.wire}.voice", "a") as f:
            f.write(json.dumps({"method": method, "params": {"threadId": "thread-1", **params}}) + "\n")

    def set(self, name, value):
        Path(f"{self.log}.{name}").write_text(value)


def wait(t, check, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        t.drain()
        if check():
            return
    raise AssertionError(t.screen())


def conversation(binary, home):
    call = Call(home)
    with Terminal([binary], call.env, columns=100, rows=36) as t:
        t.idle()
        t.send(F8)
        t.see("Listening")
        assert call.heard() == [
            "hello",
            "initializeRuntime",
            "claimVoice",
            "startTransport",
            "applyAnswer",
            "openDevices",
            "setAudioControls",
        ]
        assert call.heard("setAudioControls") == [{"controls": {"microphoneMuted": False, "speakerSuppressed": False}}]
        assert call.heard("openDevices") == [{"selection": {"microphone": None, "speaker": None, "channel": None}}]
        # Captions, then the turn that the request starts, shown once.
        call.say("thread/realtime/transcript/delta", role="user", delta="Run the ")
        call.say("thread/realtime/transcript/delta", role="user", delta="tests")
        t.see("Run the tests")
        call.say("thread/realtime/transcript/done", role="user", text="Run the tests.")
        turn = {"id": "spoken", "status": "inProgress", "error": None}
        call.say("turn/started", turn=turn)
        call.say(
            "item/started",
            turnId="spoken",
            item=dict(
                type="userMessage",
                id="u",
                content=[
                    dict(type="text", text="<realtime_delegation><input>Run the tests</input></realtime_delegation>")
                ],
            ),
        )
        call.set("peaks", "300 9000")
        call.say("thread/realtime/transcript/done", role="assistant", text="Running them now.")
        t.see("Codex is talking")
        call.say("item/completed", turnId="spoken", item=dict(type="agentMessage", id="m", text="All 12 pass."))
        call.say("turn/completed", turn=dict(turn, status="completed"))
        screen = t.until(lambda s: "All 12 pass." in s and "Esc Stop" not in s)
        title, _, chat = screen.lstrip("\n").partition("\n")
        assert "Run the tests" in title and chat.count("Run the tests") == 1, screen
        assert "delegation" not in screen and "Spoken" in chat, screen
        call.set("peaks", "300 0")
        t.see("Listening")
        # Typing silences the old answer until the next spoken words.
        t.send("hello\r")
        wait(t, lambda: call.heard("setAudioControls")[-1]["controls"]["speakerSuppressed"])
        call.say("thread/realtime/transcript/delta", role="user", delta="Thanks")
        wait(t, lambda: not call.heard("setAudioControls")[-1]["controls"]["speakerSuppressed"])
        t.see("Thanks")
        t.send("/voice stop\r")
        t.until(lambda s: "Listening" not in s and "Ending" not in s)
        assert len(call.rpc("thread/realtime/start")) == len(call.rpc("thread/realtime/stop")) == 1
        wait(t, lambda: call.heard()[-1] == "close")
        # A second call starts afresh.
        t.send("\x18v")
        t.see("Listening")
        t.send("\x11")
    assert call.heard().count("hello") == 2


def talking(binary, home):
    call = Call(home, voiceStart="Muted")
    muted = lambda: call.heard("setAudioControls")[-1]["controls"]["microphoneMuted"]
    with Terminal([binary], call.env, columns=100, rows=30) as t:
        t.idle()
        # Terminals that report releases also do so for Enter.
        t.send("/voice\r\x1b[13;1:3u")
        t.see("F9 Unmute, or hold to talk")
        t.until(lambda s: "Connecting" not in s)
        assert muted()
        t.send(F9)
        t.see("Listening while you hold F9")
        wait(t, lambda: not muted())
        time.sleep(0.4)
        t.send(F9_UP)
        t.see("Muted")
        wait(t, muted)
        t.send(F9 + F9_UP)
        t.see("F9 Mute")
        wait(t, lambda: not muted())
        t.send(F9)
        time.sleep(0.05)
        t.send(F9_UP)
        t.see("F9 Unmute")
        # Another window takes the key's release.
        t.send(F9)
        t.see("Listening while")
        t.send("\x1b[O")
        t.see("Muted")
        wait(t, muted)
        # It also works while a dialog is open.
        t.send("\x1b[I\x10")
        t.see("Commands")
        t.send(F9 + F9_UP)
        wait(t, lambda: not muted())
        t.send("\x1b")
        t.until(lambda s: "Commands  " not in s and "Ctrl-P commands" in s)
        t.send(F8)
        t.see("Voice stopped")
        t.send("\x03\x03")


def settings(binary, home):
    call = Call(home)
    with Terminal([binary], call.env, columns=100, rows=36) as t:
        t.idle()
        t.send("/voice settings\r")
        t.see("Ivy")
        t.send("\r")
        t.see("Deep")
        t.send("\x1b[B\r")
        t.until(lambda s: "Settings" in s and "Oak" in s)
        t.send("\x1b[B\r")
        t.see("AirPods")
        t.send("\x1b[B\x1b[B\r")
        t.until(lambda s: "Settings" in s and "AirPods" in s)
        assert call.heard() == ["hello", "initializeRuntime", "listDevices", "listDevices", "close"]
        t.send("\x1b")
        t.until(lambda s: "Settings " not in s or "Voice starts" not in s)
        t.send(F8)
        t.see("Listening")
        assert call.heard("openDevices")[0]["selection"]["microphone"] == "AirPods"
        t.send("\x11")
    assert "microphone=AirPods" in (home / "settings").read_text()


def trouble(binary, home):
    call = Call(home)
    with Terminal([binary], call.env, columns=120, rows=36) as t:
        t.idle()
        call.set("fail", "openDevices")
        t.send(F8)
        t.see("could not be opened")
        t.until(lambda s: "Connecting" not in s and "Ending" not in s)
        # A connection that fails once is tried again without a word.
        call.set("fail", "applyAnswer")
        t.send(F8)
        t.see("Listening")
        assert "could not connect" not in t.screen()
        call.set("fail", "inspectAudio")
        t.see("sound device was lost")
        t.until(lambda s: "Ending" not in s and "Listening" not in s)
        # Codex can end the call as well.
        t.send(F8)
        t.see("Listening")
        call.say("thread/realtime/closed", reason="transport_closed")
        t.see("connection was lost.")
        wait(t, lambda: call.heard()[-1] == "close")
        # A new conversation takes the microphone away from the old one.
        t.send(F8)
        t.see("Listening")
        t.send("/new\r")
        t.until(lambda s: "Listening" not in s and "Restored reply" in s)
        wait(t, lambda: call.heard()[-1] == "close" and len(call.rpc("thread/realtime/stop")) == 4)
        t.send("\x03\x03")


def locking(binary, home):
    call = Call(home)
    lock = home / "lock"
    with Terminal([binary], call.env, columns=120, rows=36) as t:
        t.idle()
        # A locked screen keeps the helper from starting at all.
        lock.write_text("locked")
        t.send(F8)
        t.see("Voice stopped because the screen locked")
        assert call.heard() == [] and not call.rpc("thread/realtime/start")
        lock.write_text("no")
        t.send(F8)
        t.see("Listening")
        lock.write_text("locked")
        t.until(lambda s: s.count("because the screen locked") == 2 and "Listening" not in s)
        wait(t, lambda: len(call.rpc("thread/realtime/stop")) == 1)
        # The helper was stopped where it stood, not asked to finish.
        assert "close" not in call.heard()
        t.until(lambda s: "Ending" not in s)
        lock.write_text("no")
        t.send(F8)
        t.see("Listening")
        lock.write_text("unknown")
        t.see("could not tell whether the screen is locked")
        t.send("\x03\x03")


def linux_guard(binary, home):
    """The shell version, which needs no Linux to run."""
    source = (ROOT.parent / "apps/forel/voice.blood").read_text()
    script = source.split('const LINUX_GUARD: str = "')[1].split('"\n\n')[0]
    script = script.replace("$$", "$").replace('\\"', '"').replace("\\\\", "\\")
    fake, lock = home / "loginctl", home / "lock"
    fake.write_text(f"#!/bin/sh\ncat {lock}\n")
    fake.chmod(0o700)
    env = dict(PATH=f"{home}:/usr/bin:/bin", XDG_SESSION_ID="1")

    def start(shell, *command):
        return subprocess.Popen(
            [shell, "-c", script, "sh", *command], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE
        )

    def reason(output):
        size = int.from_bytes(output[:4], "big")
        assert len(output) == size + 4, output
        return json.loads(output[4:])["type"]

    for shell in [x for x in ("/bin/sh", "/bin/dash") if os.path.exists(x)]:
        lock.write_text("yes")
        assert reason(start(shell, "echo", "ran").communicate(timeout=5)[0]) == "sessionLocked"
        # Without logind the helper runs on its own.
        for state in ("", "no"):
            lock.write_text(state)
            assert start(shell, "cat").communicate(b"hello", timeout=5)[0] == b"hello"
        for state, why in (("yes", "sessionLocked"), ("", "lockUnknown")):
            lock.write_text("no")
            p = start(shell, "sh", "-c", "echo $$; exec sleep 60")
            child = int(p.stdout.readline())
            (home / "next").write_text(state)
            (home / "next").rename(lock)
            assert reason(p.stdout.read()) == why
            p.wait(5)
            p.stdin.close()
            try:
                os.kill(child, 0)
                raise AssertionError("the helper outlived the lock")
            except ProcessLookupError:
                pass


def missing(binary, home):
    call = Call(home, helper=False)
    with Terminal([binary], call.env, columns=100, rows=30) as t:
        t.idle()
        t.send(F8)
        t.see("Voice needs the standalone Codex install")
        t.see("Voice ended")
        assert not call.rpc("thread/realtime/start")
        t.send("\x03\x03")


def taken(binary, home):
    call = Call(home)
    call.set("claim", "taken")
    with Terminal([binary], call.env, columns=100, rows=30) as t:
        t.idle()
        t.send(F8)
        t.see("Voice is in use in another terminal", timeout=8)
        t.send("\x03\x03")


def run(check, app):
    with tempfile.TemporaryDirectory() as home:
        check(app, Path(home).resolve())


if __name__ == "__main__":
    checks = (conversation, talking, settings, trouble, locking, linux_guard, missing, taken)
    # The lock of this computer must not decide the result, so the guard beside
    # this copy of the app reads a file instead.
    beside = tempfile.TemporaryDirectory()
    app = shutil.copy(Path(sys.argv[1]).resolve(), beside.name)
    if sys.platform == "darwin":
        subprocess.run(
            [
                "cc",
                "-DLOCK_FILE",
                "-framework",
                "CoreGraphics",
                "-framework",
                "CoreFoundation",
                str(ROOT.parent / "packages/terminal/macos/guard.c"),
                "-o",
                beside.name + "/forel-guard",
            ],
            check=True,
        )
    # Each has its own terminal and home folder, and mostly waits.
    with ThreadPoolExecutor(3) as pool:
        failed = False
        for check, result in [(c, pool.submit(run, c, app)) for c in checks]:
            problem = result.exception()
            print("PASS " if problem is None else "FAIL ", check.__name__)
            if problem is not None:
                failed = True
                traceback.print_exception(type(problem), problem, problem.__traceback__)
    sys.exit(failed)

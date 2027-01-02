"""End-to-end native tests. No network, login or real repository changes."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from host import Terminal

ROOT = Path(__file__).resolve().parent
ESC = "\x1b"
QUIT = "\x11"


def snapshots(binary, update):
    spacious = "/settings\r\x1b[B\x1b[C\x10"
    compact = "/settings\r\x1b[B\x1b[D\x10"
    diff = "\x18d"
    plan = "\x18p"
    unified = diff + "l\x1b[B\r"
    split = diff + "l\x1b[B\x1b[B\r"
    feedback = plan + "cExplain retries\rf"
    cases = [
        (36, 13, ""),
        (36, 13, "/"),
        (160, 32, "\x10"),
        (36, 13, "/settings\r"),
        (80, 24, ""),
        (108, 26, ""),
        (120, 36, ""),
        (160, 48, ""),
        (108, 26, "/se"),
        (108, 26, spacious),
        (108, 26, compact),
        (108, 26, "/settings\r\t"),
        (108, 26, "/review\r"),
        (108, 26, "\x10"),
        (108, 26, "/settings\r"),
        (108, 26, unified),
        (108, 26, split),
    ]
    cases.extend([(108, 26, "\x18u"), (80, 24, "\x18g"), (160, 48, "\x18z"), (139, 32, ""), (140, 32, "")])
    cases.extend([(140, 19, "\x18g"), (140, 24, ""), (140, 32, "\x18u"), (160, 48, spacious), (80, 24, "\x10")])
    active, spend, last = ["\x18u" + "\x1b[C" * n for n in (2, 3, 5)]
    cases.extend([(36, 13, "\x18u"), (80, 24, "\x18u"), (160, 48, "\x18u"), (60, 50, active)])
    cases.extend([(36, 13, spend), (80, 24, active), (108, 46, spend), (160, 48, spend), (80, 24, last)])
    activity = "\x1b[5~" * 4
    cases.append((172, 36, activity))
    pets = "/pets\r"
    multiline = "/pets dewey\r/statusline hidden\rfirst line\x1b\rsecond line"
    cases.extend([(42, 16, ""), (63, 16, ""), (64, 16, ""), (80, 24, pets), (64, 16, multiline)])
    for width, height in [(36, 13), (80, 24), (108, 26), (120, 36), (160, 48)]:
        cases.extend(
            (width, height, keys)
            for keys in [plan, plan + "e", feedback, diff, "/settings\r"]
            if (width, height, keys) not in cases
        )
    # Every case names what its terminal can do. The first group is a true-color
    # terminal that draws no pictures.
    cases = [(cols, rows, keys, "") for cols, rows, keys in cases]
    cases.extend((cols, rows, keys, "") for cols, rows, keys in [(48, 20, ""), (60, 20, diff)])
    mono = [(80, 24, ""), (36, 13, "/settings\r"), (108, 26, diff)]
    cases.extend((cols, rows, keys, "mono") for cols, rows, keys in mono)
    cases.extend((cols, rows, keys, "pixels") for cols, rows, keys in [(80, 24, ""), (48, 20, "")])
    for cols, rows, keys, profile in cases:
        suffix = {
            "\x18u": "-usage",
            active: "-usage-activity",
            spend: "-usage-spend",
            last: "-usage-chats",
            "\x18g": "-agents",
            "\x18z": "-focus",
            spacious: "-spacious",
            compact: "-compact",
            "/settings\r\t": "-input",
            "/review\r": "-review",
            "": "",
            "/se": "-slash",
            "/": "-slash",
            "\x10": "-palette",
            "/settings\r": "-settings",
            activity: "-activity",
            pets: "-pets",
            multiline: "-pet-draft",
            unified: "-changes",
            split: "-split",
            plan: "-plan",
            plan + "e": "-edit",
            feedback: "-feedback",
            diff: "-diff",
        }[keys]
        path = ROOT / "snapshots" / f"{cols}x{rows}{suffix}{profile and '-' + profile}.txt"
        argv = [binary, "--snapshot", str(cols), str(rows), keys, profile]
        result = subprocess.check_output(argv, text=True, timeout=5)
        # Without colors, a second block says how each cell is drawn.
        assert len(result.splitlines()) == rows * (2 if profile == "mono" else 1), (cols, rows, profile)
        assert "·" not in result and ESC not in result
        if update:
            path.write_text(result)
        assert result == path.read_text(), f"Review {path.name} with make snapshots"
    print(f"PASS  {len(cases)} native snapshots")


def inspector_resize(binary):
    with tempfile.TemporaryDirectory() as home:
        env = dict(
            os.environ,
            FOREL_CONFIG=home + "/settings",
            HOME=home,
            NO_COLOR="1",
            TERM="xterm-256color",
            COLORTERM="truecolor",
        )
        with Terminal([binary, "--demo"], env, columns=140, rows=32) as t:
            t.see("Inspector")
            t.send("\x18g")
            t.see("› ● Atlas")
            # Mono terminals still get reverse video, plus a text focus marker.
            assert re.search(rb"\x1b\[(?:[0-9]+;)*7(?:;[0-9]+)*m", t.raw)
            t.resize(140, 19)
            t.see("› ● Atlas")
            t.send("\r")
            screen = t.see("‹ Main › Atlas")
            # The pane is about the subagent now, and named after it.
            assert "Trace reconnects" in screen and "Atlas ›" in screen and "Inspector" not in screen
            t.send(QUIT)
    print("PASS  Agent focus and activation across resize with NO_COLOR")


def agent_reader(binary):
    with tempfile.TemporaryDirectory() as home:
        settings = Path(home, "settings.json")
        settings.write_text(
            json.dumps(
                {
                    "version": 2,
                    "values": [
                        "theme=Midnight",
                        "density=Comfortable",
                        "status=Compact",
                        "activity=Detailed",
                        "panes=Both",
                        "sessionsWidth=36",
                        "inspectorWidth=42",
                        "finishedAgents=On",
                    ],
                }
            )
        )
        env = dict(os.environ, FOREL_CONFIG=str(settings), HOME=home)
        with Terminal([binary, "--demo"], env, columns=172, rows=36) as t:
            t.see("Inspector")
            t.send("unsent draft\x18g")
            t.see("› ● Atlas")
            t.send("\x1b[B")
            screen = t.see("› ✓ Nova")
            # The tree is in the conversation, and the draft stays below it.
            assert "Main  3 agents" in screen and "unsent draft" in screen
            t.send("i")
            t.see("› ✓ Nova", absent="Stop Nova?")
            t.send("\x1b[Ai")
            t.see("Stop Atlas?")
            t.send("n\x1b[B\r")
            t.see("‹ Main › Nova")
            t.see("Test duplicate events")
            t.see("rg cursor src/transport")
            t.send("\t\r")
            t.see("src/transport/client.ts:47")
            t.resize(80, 24)
            t.see("‹ Main › Nova")
            t.send(ESC)
            t.see("› ✓ Nova", absent="‹ Main")
            t.send(ESC)
            t.see("unsent draft", absent="Esc Back")
            # A click in the Inspector goes straight to the transcript, and one Esc back.
            t.resize(172, 36)
            # Only the Inspector has two spaces there.
            screen = t.see("Vega  Worker").splitlines()
            y = next(i for i, line in enumerate(screen) if "Vega  Worker" in line)
            t.click(screen[y].index("Vega  Worker"), y)
            t.see("‹ Main › Vega")
            t.send(ESC)
            t.see("unsent draft", absent="‹ Main")
            t.send("\x15")
            t.see("Ask Codex")
            t.send(QUIT)
    print("PASS  agent transcript, nested tool focus, drawer resize and draft restoration")


def pet_controls(binary):
    with tempfile.TemporaryDirectory() as home:
        settings = Path(home, "settings.json")
        env = dict(os.environ, FOREL_CONFIG=str(settings), HOME=home, CODEX_HOME=home, TERM="xterm-256color")
        for name in ("TERM_PROGRAM", "KITTY_WINDOW_ID", "GHOSTTY_RESOURCES_DIR"):
            env.pop(name, None)
        with Terminal([binary, "--demo"], env, columns=108, rows=26) as t:
            # Without pictures nothing stands in for the pet, and the composer
            # starts at the edge.
            screen = t.see("Ask Codex")
            assert "▐" not in screen and "•‿•" not in screen
            t.send("/pets\r")
            t.see("Pets    1 / 12")
            t.see("cannot show pets")
            t.send("dewey")
            t.see("Dewey")
            t.send("\r")
            t.see("Ask Codex", absent="Pets    ")
            t.send(QUIT)
        assert "pet=Dewey" in json.loads(settings.read_text())["values"]
        with Terminal([binary, "--demo"], env, columns=42, rows=16) as t:
            t.see("Replay")
            t.send("/pet off\r")
            t.see("Replay", absent="/pet off")
            t.send(QUIT)
        assert "pet=Off" in json.loads(settings.read_text())["values"]
    print("PASS  pet picker without pictures, persistence and /pet off")


def selection(binary):
    # Exercise actual SGR pointer capture and forwarded Kitty Super keys without
    # reading or changing the desktop clipboard.
    with tempfile.TemporaryDirectory() as home:
        clip = Path(home, "clipboard")
        prefs = Path(home, "settings")
        prefs.write_text(json.dumps(dict(version=2, values=["spell=Off", "select=On", "deselect=On"])))
        for name in ("pbcopy", "pbpaste", "wl-copy", "wl-paste"):
            helper = Path(home, name)
            op = ">" if name.endswith("copy") else "<"
            helper.write_text(f'#!/bin/sh\n/bin/cat {op} "$TEST_CLIPBOARD"\n')
            helper.chmod(0o700)
        env = dict(os.environ, PATH=home, FOREL_CONFIG=str(prefs), TEST_CLIPBOARD=str(clip))
        with Terminal([binary, "--demo"], env, columns=140, rows=40) as t:
            screen = t.see("▸ Session").splitlines()
            y = next(i for i, line in enumerate(screen) if "▸ Session" in line)
            x = screen[y].index("▸ Session")
            t.click(x, y)
            assert "Session" in t.see("Actions ›").splitlines()[y]
            t.click(x, y)
            assert "▸ Session" in t.see("▸ Session", absent="Actions ›").splitlines()[y]
            t.send(ESC)
            t.see("Ask Codex")
            t.send("One two three")
            screen = t.see("One two three").splitlines()
            y = next(i for i, line in enumerate(screen) if "One two three" in line)
            x = screen[y].index("two")
            t.send(f"\x1b[<0;{x + 1};{y + 1}M\x1b[<32;{x + 3};{y + 1}M\x1b[<0;{x + 3};{y + 1}m")
            t.see("Copied")
            assert clip.read_text() == "two"
            t.send("Q")
            t.see("One Q three")
            t.send("\x1a")
            t.see("One two three", absent="Copied")
            t.send("\x1b[1;2D" * 3 + "\x1b[99;9u")
            t.see("Copied")
            assert clip.read_text() == "two"
            t.send("\x1b[97;9u\x1b[120;9u")
            t.see("Ask Codex", absent="One two three")
            assert clip.read_text() == "One two three"
            t.send("\x1b[118;9u")
            t.see("One two three")
            t.send(QUIT)
            t.see("Quit workspace?")
            t.send("\x1b[B\r")
    print("PASS  stationary headings, copy on release, draft replacement, undo and Cmd-A/C/X/V")


def save_before_quit(binary):
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        for blocked in (False, True):
            parent = home / ("blocked" if blocked else "ready")
            if blocked:
                parent.write_text("Temporary file in place of a directory")
            else:
                parent.mkdir()
            prefs = parent / "settings.json"
            env = dict(os.environ, HOME=tmp, FOREL_CONFIG=str(prefs))
            with Terminal([binary, "--demo"], env, columns=80, rows=24) as t:
                t.see("Replay")
                t.send("/settings\r")
                t.see("Auto")
                # A single input batch can finish before the next screen paint.
                t.send("\x1b[C\x1b[C" + QUIT)
                if blocked:
                    t.see("Quit workspace?")
                    t.see("1 unsaved")
                    t.send("\r")
                    t.see("Unsaved", absent="Quit workspace?")
                    parent.rename(home / "obstruction")
                    parent.mkdir()
                    t.send("\x12")
                    t.see("Replay", absent="Unsaved")
                    t.send(QUIT)
            assert "theme=Midnight" in json.loads(prefs.read_text())["values"]
    print("PASS  immediate quit persists preferences and failed saves stay retryable")


def overlay_input(binary, env):
    with Terminal([binary, "--demo"], env, columns=36, rows=13) as t:
        t.see("Ask Codex")
        t.send("/")
        y = next(i for i, line in enumerate(t.see("Tab Complete").splitlines()) if "Tab Complete" in line)
        # The hint covers the conversation, and must stay inert.
        for x in (4, 20, 30):
            t.click(x, y)
            t.send("s")
            t.see("› /s", absent="Turn diff")
            t.send("\x7f")
            t.see("Tab Complete", absent="› /s")
        menu = t.see("/plan").splitlines()
        y = next(i for i, line in enumerate(menu) if "/plan" in line)
        t.click(menu[y].index("/plan"), y)
        t.see("› /plan", absent="Tab Complete")
        t.send(QUIT)
        t.see("Quit workspace?")
        t.send("\x1b[B\r")
    with Terminal([binary, "--demo"], env, columns=108, rows=26) as t:
        before = t.see("10% context").splitlines()
        t.send("\x10")
        opened = t.see("Tab Insert").splitlines()
        assert opened[0] == before[0] and opened[-1] == before[-1]
        row = next(i for i, line in enumerate(opened) if "Commands" in line and "✕" in line)
        t.click(opened[row].index("✕"), row)
        t.see("Ask Codex", absent="Type to filter")
        t.send(QUIT)
    with Terminal([binary, "--demo"], env, columns=36, rows=13) as t:
        t.see("Replay")
        t.send("/review " + "Inspect this section. " * 9 + "LastItem\r")
        t.see("Pg↑↓ Read", absent="LastItem")
        t.send("\x1b[6~" * 8)
        t.see("LastItem")
        t.send(ESC)
        t.see("LastItem", absent="Start review")
        t.send(QUIT)
        t.see("Quit workspace?")
        t.send("\x1b[B\r")
    print("PASS  autocomplete, docked dialogs, review scrolling and draft retention")


def background(binary):
    """Auto, the default for a new install, waits for the terminal's color."""
    with tempfile.TemporaryDirectory() as home:
        env = dict(os.environ, FOREL_CONFIG=home + "/settings", HOME=home, TERM="xterm-256color", COLORTERM="truecolor")
        env.pop("NO_COLOR", None)
        color = re.compile(rb"[34]8[:;]2[:;]")
        with Terminal([binary, "--demo"], env, columns=140, rows=32) as t:
            t.see("Replay")
            assert not color.search(t.raw)
            t.send("\x1b]11;rgb:1e1e/1e1e/2e2e\x1b\\")
            end = time.monotonic() + 4
            while not color.search(t.raw) and time.monotonic() < end:
                t.drain()
            assert color.search(t.raw), "The reported background was ignored"
            t.see("Ask Codex")
            t.send(QUIT)
    print("PASS  the Auto theme follows the terminal background")


def demo(binary, env):
    with Terminal([binary, "--demo"], env, columns=108, rows=26) as t:
        t.see("Replay")
        assert b"\x1b[?1003h" in t.raw and b"\x1b[?1006h" in t.raw
        screen = t.see("Changed 2 files")
        thumb = next(i + 1 for i, row in enumerate(screen.splitlines()) if row.rstrip().endswith("▌"))
        t.send(f"\x1b[<35;108;{thumb}M")
        t.see("█")
        t.send(f"\x1b[<0;107;{thumb}M\x1b[<32;91;1M\x1b[<0;91;1m")
        assert any("› The activity list" in row and "14:32" in row for row in t.see("14:32").splitlines())
        t.see("Ctrl-O Latest")
        t.send("\x0f")
        screen = t.see("Changed 2 files", absent="Ctrl-O Latest")
        row = next(i for i, line in enumerate(screen.splitlines()) if "Changed 2 files" in line)
        t.click(screen.splitlines()[row].index("Changed 2 files"), row)
        t.see("src/client.ts")
        t.send("g")
        t.see("Changed files")
        t.send("\x1b[B\r")
        t.see("test/reconnect.ts", absent="Changed files")
        t.send(ESC)
        t.see("Ask Codex")
        t.send("\x10")
        t.see("Type to filter")
        t.send("/settings\r")
        t.see("Theme  ")
        t.send("\x1b[C")
        t.see("Monokai")
        t.send("\x1b[C")
        t.see("Midnight")
        t.send(ESC)
        t.see("Ask Codex", absent="Midnight")
        t.send("/se")
        t.see("/settings")
        t.send("\t")
        t.see("/settings", absent="Tab Complete")
        t.send("\x15")
        t.see("Ask Codex")
        t.send("\x18pe")
        t.see("Save")
        t.send("\x15Local change\x13")
        t.see("Your revision")
        t.send("a")
        t.see("Requires an idle live connection")
        t.see("Your revision", absent="Implement this plan")
        t.resize(80, 24)
        t.see("Your revision")
        t.send(ESC)
        t.see("Ask Codex")
        t.send("\x18d")
        t.see("src/client.ts")
        t.resize(28, 8)
        t.see("Resize to")
        t.resize(108, 26)
        t.see("src/client.ts")
        t.send(QUIT)
    assert b"\x1b[?1049l" in t.raw
    prefs = json.loads(Path(env["FOREL_CONFIG"]).read_text())
    assert "width" not in prefs and "theme=Midnight" in prefs["values"], prefs
    print("PASS  inline diff, file picker, modal, settings, slash, plan edit, resize and tty restoration")


def server(binary, env):
    trace = Path(env["TRANSCRIPT"])

    def calls():
        found = [
            msg
            for msg in map(json.loads, trace.read_text().splitlines())
            if (msg.get("method") != "thread/list" or "sortKey" not in msg["params"])
            # Reasoning levels and speeds load on their own.
            and (msg.get("method") != "model/list" or "includeHidden" not in msg["params"])
            # So does the decision about the folder.
            and (msg.get("method") != "config/read" or "cwd" not in msg["params"])
        ]
        # So do the keys, once.
        keys = next((i for i, msg in enumerate(found) if msg.get("method") == "config/read"), len(found))
        return found[:keys] + found[keys + 1 :]

    with Terminal([binary], env, columns=138, rows=34) as t:
        t.idle()
        # Enter runs the top match. Text that matches nothing stays, and never
        # reaches the server, even with bracketed paste and multiple events.
        t.send("/pla\r/zzz\r")
        screen = t.see("Unknown command")
        assert "Plan" in screen.splitlines()[-1] and "› /zzz" in screen
        t.send("\x03/cod\r")
        t.see("Ask Codex", absent="Describe your plan")
        t.send("\x1b[200~/sidebar keep these words\x1b[201~\r")
        assert "/sidebar keep these words" in t.see("Unknown command")
        t.send("\x03\x1b[200~draft 界\r\nanother line\x1b[201~\x10plan\t")
        screen = t.see("/plan draft 界")
        assert "another line" in screen
        t.send("\x1a")
        assert "another line" in t.see("draft 界", absent="/plan")
        t.send("\x03")
        t.see("Ask Codex", absent="draft 界")
        assert len(calls()) == 3
        t.send("\x1b[200~two\r\nlines\x1b[201~")
        t.see("lines")
        assert len(calls()) == 3
        t.send("\r")
        t.see("Hello 界")
        t.see("Done")
        t.idle()
        assert b"Unrelated thread" not in t.raw and b"\x1b]52" not in t.raw
        assert calls()[-1]["params"]["input"][0]["text"] == "two\nlines"
        t.send("\x18d")
        t.see("+ new value")
        t.send(ESC)
        t.see("Ask Codex")
        t.send("/plan make a plan\r")
        t.see("Working proposal")
        t.see("Progress")
        t.see("what to change")
        t.see("Final plan")
        assert calls()[-1]["params"]["collaborationMode"]["mode"] == "plan"
        t.send("\x18pe\x1b[97;9u# Better\r- Verify\x13")
        t.see("Your revision")
        t.send("a")
        t.see("Implement this plan", absent="Implement this plan?")
        t.see("Hello 界")
        t.idle()
        t.send("\x1b[5~")
        t.see("Plan  Submitted", absent="Edit plan")
        t.send("\x0f")
        t.see("Done", absent="Ctrl-O Latest")
        params = calls()[-1]["params"]
        assert params["collaborationMode"]["mode"] == "default"
        assert params["input"][0]["text"].endswith("# Better\n- Verify")
        t.send("\x18p")
        t.see("Read-only", absent="a Implement")
        t.send("eac")
        t.see("Read-only", absent="Save")
        t.send(ESC)
        t.see("Ask Codex")
        book = json.loads(Path(env["FOREL_CONFIG"] + ".plan-thread-1").read_text())
        assert params["input"][0]["text"] == "Implement the following plan:\n\n" + book["submissions"][0]["text"]
        t.send("steering\r")
        t.see("Running now")
        t.send("follow-up\t")
        t.see("1 queued")
        queued = t.see("Send now")
        assert "follow-up" in queued and calls()[-1]["method"] == "turn/start"
        t.send("immediate\r")
        screen = t.see("Running now received", absent="Sending…")
        assert screen.count("immediate") == 1 and "1 queued" in screen
        row = next(i for i, line in enumerate(screen.splitlines()) if "Send now" in line and "follow-up" in line)
        t.click(screen.splitlines()[row].index("Send now"), row)
        t.see("Running now received received", absent="1 queued")
        t.idle()
        assert [call["method"] for call in calls()[-2:]] == ["turn/steer"] * 2
        t.send("approve\r")
        screen = t.see("More")
        assert "echo req-A" in screen and "in /tmp" in screen and "requestApproval" not in screen
        # Letters belong to the draft until the user turns to the card.
        assert "Ctrl-X q to review" in screen
        t.send("say")
        t.see("› say")
        t.send("\x15")
        assert calls()[-1]["method"] == "turn/start"
        t.answer("r", "echo req-A")
        t.see("requestApproval", absent="Allow once")
        t.send("y")
        t.see("Raw request")
        t.send("r")
        t.see("echo req-A", absent="Raw request")
        t.send("\x1b[200~y\r\x1b[201~\r")
        time.sleep(0.1)
        assert calls()[-1]["method"] == "turn/start"
        t.send("\x1b[6~" * 5)
        t.answer("y", "echo req-A")
        t.answer("n", "echo 42")
        t.see("No permission granted")
        t.idle()
        assert calls()[-3:] == [
            {"id": "req-A", "result": {"decision": "accept"}},
            {"id": 42, "result": {"decision": "decline"}},
            {"id": "req-B", "error": {"code": -32601, "message": "Unsupported client request"}},
        ]
        t.send("wait\r")
        t.see("Working")
        t.send("\x03")
        t.see("Interrupted.")
        assert calls()[-1]["params"] == {"threadId": "thread-1", "turnId": "turn-1"}
        t.send("/review\r")
        t.see("Uncommitted changes")
        t.send(ESC)
        t.idle(absent="Uncommitted changes")
        assert calls()[-1]["method"] == "turn/interrupt"
        t.send("/review\r\r")
        t.see("Base branch")
        t.send(ESC)
        t.see("Uncommitted changes")
        t.send(ESC)
        t.idle(absent="Uncommitted changes")
        assert calls()[-1]["method"] == "turn/interrupt"
        t.send("/review\r\x1b[B\r")
        t.see("Review complete")
        t.send("/review\r\x1b[B\r")
        t.see("Still reviewing")
        t.send(ESC)
        t.idle(absent="Reviewing")
        assert calls()[-1]["params"]["turnId"] == "review-delegate"
        t.send("ask\r")
        t.answer("2\r", "Which platform?")
        t.see("Name the library.")
        t.send('test "ui"\r')
        t.idle()
        assert calls()[-1]["result"]["answers"] == {"os": {"answers": ["macOS"]}, "name": {"answers": ['test "ui"']}}
        t.send("files\r")
        t.answer("n", "+pending change")
        t.idle()
        # With no patch to review the turn goes on. Refusing a reviewed edit stops it.
        assert calls()[-2:] == [
            {"id": key, "result": {"decision": decision}}
            for key, decision in (("missing", "decline"), ("present", "cancel"))
        ]
        t.send("history\r")
        t.see("line-49")
        t.send("\x1b[5~")
        before = t.see("Ctrl-O Latest")
        Path(str(trace) + ".continue").touch()
        after = t.idle()

        # The state in both side panes changes as the turn finishes.
        def transcript(screen):
            return [line[28:105].rstrip() for line in screen.splitlines()[2:14]]

        assert "line-" in "".join(transcript(before))
        assert transcript(before) == transcript(after)
        t.send("\x0f")
        t.see("Fresh output")
        t.send("/config\r")
        t.see("Theme")
        t.send("reason")
        t.see("Reasoning summary")
        # Codex's own settings can change once its config has been read.
        t.see("Codex   Ready")
        t.send("\r\r")
        t.see("Concise")
        assert calls()[-1]["params"]["expectedVersion"] == "v1"
        t.send(ESC)
        t.see("Fresh output", absent="Reasoning summary")
        # The list opens on the model in use.
        t.send("/model\r")
        t.see("other-model")
        t.send(ESC + "[B\r")
        t.see("other-model", absent="A second fixture")
        t.send("/mcp\r")
        screen = t.see("wide 界")
        auth = [line.index("OAuth") for line in screen.splitlines() if "OAuth" in line]
        assert len(auth) == 2 and auth[0] == auth[1], screen
        assert "125" in screen and "Error" in screen
        t.see("fixture-server")
        t.send("\r")
        t.see("MCP   fixture-server")
        t.see("get")
        t.send(ESC)
        t.see("MCP servers")
        t.send(ESC)
        t.see("Fresh output", absent="fixture-server")
        t.send("/plugins\r")
        t.see("plan-check")
        t.see("Marketplace error")
        t.send("plan\r")
        t.see("Checks implementation plans.")
        t.see("2.2.0")
        t.send(ESC)
        t.see("plan-check", absent="alpha")
        t.send("\x12")
        t.see("Catalog unavailable")
        t.send("\x12")
        t.see("Loading Plugins")
        t.send(ESC)
        t.idle(absent="Loading Plugins")
        t.send("/settings\r")
        time.sleep(0.5)
        t.see("Theme", absent="No plugins")
        t.send(ESC)
        t.idle(absent="Theme")
        t.send("/plugins\r")
        t.see("exceeds 32 MiB", timeout=12)
        t.send(ESC)
        t.idle(absent="exceeds 32 MiB")
        t.send("/reload\r")
        t.see("Reloaded 1 skills")
        t.send("chart flowchart LR;A[Read] --> B[Write]\r")
        t.see("Mermaid")
        t.send("\x18m")
        # Without a tool that draws diagrams the viewer has just the source.
        if sys.platform == "darwin" or shutil.which("rsvg-convert", path=env["PATH"]):
            t.see("s Source")
            t.see("+/- Zoom")
            t.send("s")
            t.see("s Preview")
        t.see("c Copy source")
        t.see("flowchart LR")
        t.send(ESC)
        t.idle(absent="c Copy source")
        t.send("/resume\r")
        # The sidebar behind the dialog names it too, so wait for the count.
        t.see("Resume    1 / 1")
        t.send("\r")
        # It began somewhere else.
        t.see("Which folder should Codex work in?")
        t.send("\r")
        # Nobody has said yet whether that folder can be trusted.
        t.see("Trust this folder?")
        t.send("\x1b[B\r")
        t.see("Restored reply", absent="Trust this folder?")
        assert "Better" in Path(env["FOREL_CONFIG"] + ".plan-thread-1").read_text()
        t.send("/provider\r")
        t.see("OpenRouter")
        t.send("\r")
        # The new thread stays in that folder, and Codex would trust it for good.
        t.see("Trust this folder?")
        t.send("\x1b[B\r")
        t.see("Restored reply", absent="Trust this folder?")
        t.idle()
        assert calls()[-1]["params"]["modelProvider"] == "openrouter"
        t.send("b")
        t.see("openrouter")
        t.send("ad\r")
        t.see("Rejected turn")
        t.send("\x15disconnect\r")
        t.see("Disconnected")
        t.see("forel resume provider-thread")
        count = len(calls())
        t.send("offline draft\x18t")
        t.see("Search sessions")
        t.send("\r")
        t.see("forel resume thread-1", absent="offline draft")
        t.send("second offline draft\r")
        t.see("Restart forel")
        # The list keeps the order the threads were opened in, so this one is last.
        t.send("\x18t\x1b[B\r")
        t.see("offline draft", absent="second offline draft")
        assert len(calls()) == count
        t.send(QUIT)
        t.see("Quit workspace?")
        t.see("2 drafts")
        t.send("\x1b[B\r")
    print(
        "PASS  JSON-RPC, streaming, approvals, questions, review, scroll history, models, provider, reload and resume"
    )


def plan_answers(binary, env):
    path = env["FOREL_CONFIG"] + ".question-test"
    env = dict(env, FOREL_CONFIG=path)
    with Terminal([binary], env, columns=100, rows=28) as t:
        t.idle()
        t.send("/plan ask\r")
        t.see("Which platform?")
        t.see("Target")
        t.answer("2")
        t.see("› 2  macOS")
        t.send("\r")
        t.see("Name the library.")
        t.send("test name\x02")
        t.see("› 2  macOS")
        t.send("\x1b[A")
        t.see("› 1  Linux")
        t.send("\r")
        t.see("test name")
        t.send("\r")
        screen = t.see("Title   →  test name", absent="Ctrl-B Back")
        assert "? Target  →  Linux" in screen and "Which platform?" not in screen and "Second target" not in screen, (
            screen
        )
        t.idle()
        t.send(QUIT)
    records = Path(path + ".plan-thread-1")
    assert json.loads(records.read_text())["dialogues"][0]["answers"] == ["Linux", "test name"]
    with Terminal([binary, "resume", "thread-1"], dict(env, TEST_QUESTIONS="1"), columns=100, rows=28) as t:
        screen = t.see("Title   →  test name", absent="Esc Skip")
        assert screen.index("Target  →  Linux") < screen.index("Plan after questions"), screen
        t.send(QUIT)
    print("PASS  Plan choices, Back, visible question pairs and passive history on resume")


def force_stop(binary, env):
    with Terminal([binary], dict(env, STALLED_REVIEW="1"), columns=108, rows=26) as t:
        t.idle()
        t.send("/review\r\x1b[B\r")
        t.see("Still reviewing")
        t.send("preserve draft")
        t.see("preserve draft")
        t.send(ESC)
        t.see("Stopping")
        t.see("Force stop", timeout=7)
        t.send("\x03")
        t.see("Disconnected")
        t.see("preserve draft")
        t.send(QUIT)
        t.see("Quit workspace?")
        t.send("\x1b[B\r")
    print("PASS  unresponsive review, explicit force stop, draft preservation")


if __name__ == "__main__":
    binary = str(Path(sys.argv[1]).resolve())
    snapshots(binary, "--update" in sys.argv)
    inspector_resize(binary)
    agent_reader(binary)
    background(binary)
    pet_controls(binary)
    selection(binary)
    save_before_quit(binary)
    with tempfile.TemporaryDirectory() as home:
        codex = Path(home, "codex")
        shutil.copyfile(ROOT / "fake_codex.py", codex)
        codex.chmod(0o700)
        env = dict(
            os.environ,
            PATH=home + os.pathsep + os.environ["PATH"],
            CODEX_HOME=home,
            FOREL_CONFIG=home + "/settings.json",
            TRANSCRIPT=home + "/requests.jsonl",
            # Diagrams need a terminal that shows pictures, wherever this runs.
            TERM="xterm-ghostty",
            TERM_PROGRAM="ghostty",
            COLORTERM="truecolor",
        )
        for name in ("NO_COLOR", "TMUX", "SSH_TTY", "SSH_CONNECTION"):
            env.pop(name, None)
        overlay_input(binary, env)
        demo(binary, env)
        # This peer follows a script and stops at requests that are not part of it.
        saved = Path(env["FOREL_CONFIG"])
        settings = json.loads(saved.read_text()) if saved.exists() else dict(version=3, values=[])
        saved.write_text(json.dumps(dict(settings, values=[*settings["values"], "names=Off"])))
        server(binary, env)
        plan_answers(binary, env)
        force_stop(binary, env)

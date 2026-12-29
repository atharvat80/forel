#!/usr/bin/env python3
"""Keys do what the screen says in every tab, and a slow helper holds up nothing."""

import json
import re
import shutil
import sys
import tempfile
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from host import Terminal
from parity import TALK, Codex, copied, git, leave, message, stay_there

F10 = "\x1b[21~"


def preferences(codex, *values):
    (codex.home / "prefs").write_text(json.dumps(dict(version=2, values=list(values))))


def ctrl_j_after_paste(binary, home):
    """Ctrl-J after a multiline paste adds a line and only Enter sends the draft."""
    codex = Codex(home, threads=dict(main=dict(turns=TALK)))
    with Terminal([binary, "resume", "main"], codex.env, columns=110, rows=36) as t:
        t.see("Reply to Third")
        t.idle()
        pasted = "Uploaded\nDeployed\n  example.org\nCurrent version"
        t.send(f"\x1b[200~{pasted}\x1b[201~")
        t.see("Current version")
        t.send("\x0a")  # A terminal without the Kitty keyboard protocol.
        t.settle()
        assert not codex.calls("turn/start")
        t.send("next line")
        t.see("next line")
        t.send("\r")
        t.until(lambda s: codex.calls("turn/start"))
        assert [p["input"][0]["text"] for p in codex.calls("turn/start")] == [pasted + "\nnext line"]
        leave(t)


def new_line_key(binary, home):
    """One more key for a new line goes through the settings and leaves Enter to sending."""
    codex = Codex(home)

    def settings(**keys):
        codex.rules(
            threads=dict(main=dict(turns=TALK)),
            results={
                "config/read": dict(config=dict(tui=dict(keymap=keys)), layers=[]),
                "config/batchWrite": dict(status="ok", version="v2"),
            },
        )

    settings()
    with Terminal([binary, "resume", "main"], codex.env, columns=110, rows=36) as t:
        t.see("Reply to Third")
        t.idle()
        t.send("/keymap\r")
        t.see("Change keys")
        t.send("New line\r")
        t.see("Now   Shift-Enter / Ctrl-J / Alt-Enter")
        t.send("\x1b[B\r")
        t.see("One more key")
        keys = ["ctrl-j", "shift-enter", "alt-enter", "f10"]
        settings(editor=dict(insert_newline=keys))
        t.send(F10)
        t.until(lambda s: codex.calls("config/batchWrite"))
        edit = codex.calls("config/batchWrite")[0]["edits"][0]
        assert (edit["keyPath"], edit["value"]) == ("tui.keymap.editor.insert_newline", keys), edit
        t.idle()
        t.send("one")
        t.see("› one")
        t.send(F10)
        t.idle()
        t.send("two")
        t.see("two")
        assert not codex.calls("turn/start")
        t.send("\r")
        t.until(lambda s: codex.calls("turn/start"))
        assert codex.calls("turn/start")[0]["input"][0]["text"] == "one\ntwo"
        leave(t)


def leave_vim(binary, home):
    """Vim turned off in one tab is off in the others, from the first letter on."""
    codex = Codex(home, threads=dict(main=dict(turns=TALK)))
    preferences(codex, "vim=On")
    with Terminal([binary, "resume", "main"], codex.env, columns=110, rows=36) as t:
        t.see("Reply to Third")
        t.see("NORMAL")
        # From Commands, so that the first tab is still in Normal mode.
        t.send("\x10")
        t.see("Type to filter")
        t.send("new\r")
        t.see("NORMAL", absent="Reply to Third")
        t.idle()
        t.send("i/vim")
        t.see("› /vim")
        t.send("\r")
        t.until(lambda s: "NORMAL" not in s and "› /vim" not in s)
        t.idle()
        t.send("/resume main\r")
        t.see("Reply to Third", absent="NORMAL")
        t.send("x")
        t.see("› x")
        leave(t)


def own_editor(binary, home):
    """The editor gets its arguments whole, and a draft it leaves alone stays as it was."""
    codex = Codex(home)
    codex.rules(
        threads=dict(main=dict(turns=TALK)),
        results={
            "config/read": dict(config=dict(tui=dict(keymap={"global": dict(open_external_editor="f10")})), layers=[])
        },
    )
    (home / "my tools").mkdir()
    editor = home / "my tools" / "my editor"
    editor.write_text(
        "#!/usr/bin/env python3\nimport json, os, sys\n"
        "row = [sys.argv[1:-1], open(sys.argv[-1], newline='').read()]\n"
        "open(os.environ['EDITED'] + '.at', 'a').write(sys.argv[-1] + '\\n')\n"
        "open(os.environ['EDITED'], 'a').write(json.dumps(row) + '\\n')\n"
    )
    editor.chmod(0o700)
    log = home / "edited"
    # An empty VISUAL is as good as none.
    env = dict(codex.env, VISUAL=" ", EDITOR=f"'{editor}' --wait \"two words\" $HOME;x", EDITED=str(log))
    rows = lambda: [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []
    with Terminal([binary, "resume", "main"], env, columns=110, rows=36) as t:
        t.see("Reply to Third")
        t.until(lambda s: codex.calls("config/read"))
        t.idle()
        t.send("one  ")
        t.see("› one")
        for _ in range(2):
            t.send("\x1b\r")
            t.idle()
        for n in (1, 2):
            t.send(F10)
            t.until(lambda s, n=n: len(rows()) == n and "› one" in s)
            t.idle()
        flags = ["--wait", "two words", "$HOME;x"]
        assert rows() == [[flags, "one  \n\n"]] * 2, rows()
        # The draft was where no command of Codex can write, and is gone again.
        for path in Path(f"{log}.at").read_text().splitlines():
            assert path.startswith(f"{home.resolve()}/editor/") and path.endswith(".md"), path
            assert not Path(path).exists()
        # Codex may write everywhere under the home folder, so there is no such place.
        loose = dict(type="workspaceWrite", writableRoots=[str(home)])
        codex.say("thread/settings/updated", threadId="main", threadSettings=dict(cwd=str(home), sandboxPolicy=loose))
        t.idle()
        t.send(F10)
        t.see("Not opened. Codex could change your draft")
        assert len(rows()) == 2
        leave(t)


SPELLER = """#!{python}
import json, sys, time
from pathlib import Path
home = Path({home!r})
for line in sys.stdin:
    r = json.loads(line)
    with open(home / "asked", "a") as f:
        f.write(json.dumps(r) + "\\n")
    while not (home / "answer").exists():
        time.sleep(0.01)
    at = r["text"].find("zorp")
    found = [dict(word="zorp", offset=at, guesses=["corp"], grammar=False, ready=True, message="")]
    print(json.dumps(dict(source="AppKit", issues=found if at >= 0 else [])), flush=True)
"""
WAVY = re.compile(rb"\x1b\[(?:[0-9:]+;)*4(?::3)?(?:;[0-9;:]*)?m(\w+)")


def check_again(binary, home):
    """A spelling check that a switch cancelled runs again on the way back, for its own tab."""
    app = home / "app"
    app.mkdir()
    shutil.copy2(binary, app / "forel")
    (app / "forel-spell").write_text(SPELLER.format(python=sys.executable, home=str(home)))
    (app / "forel-spell").chmod(0o700)
    codex = Codex(home, threads=dict(main=dict(turns=TALK), other=dict(turns=[message("one", "Elsewhere")])))
    preferences(codex, "pet=Off", "panes=Chat only")
    env = dict(codex.env, TERM="xterm-256color", COLORTERM="truecolor")
    log = home / "asked"
    asked = lambda: [json.loads(x)["text"] for x in log.read_text().splitlines()] if log.exists() else []

    def switch(t, to):
        t.send("\x18t")
        t.see("Search sessions")
        t.send("\r")
        t.see(to, absent="Search sessions")

    with Terminal([str(app / "forel"), "resume", "main"], env, columns=100, rows=30) as t:
        t.see("Reply to Third")
        t.idle()
        t.send("/resume other\r")
        t.see("Reply to Elsewhere")
        t.idle()
        t.send("zorp here")
        t.until(lambda s: asked() == ["zorp here"])
        switch(t, "Reply to Third")
        t.send("fine words")
        t.until(lambda s: asked()[1:] == ["fine words"])
        (home / "answer").touch()
        t.idle()
        assert not WAVY.findall(t.raw), WAVY.findall(t.raw)
        switch(t, "Reply to Elsewhere")
        t.until(lambda s: WAVY.findall(t.raw))
        assert set(WAVY.findall(t.raw)) == {b"zorp"}
        t.idle()
        time.sleep(0.3)
        t.drain()
        assert asked() == ["zorp here", "fine words", "zorp here"], asked()
        t.send("\x03")
        t.see("Draft cleared")
        leave(t)


def unseen_pet(binary, home):
    """Bundled pets wait for a visible placement and never start downloads."""
    codex = Codex(home, threads=dict(main=dict(turns=TALK)))
    preferences(codex, "panes=Chat only", "pet=Rocky", "effects=Off")
    asked = home / "downloads"
    (home / "curl").write_text(f'#!/bin/sh\necho x >> "{asked}"\nexit 1\n')
    (home / "curl").chmod(0o700)
    env = dict(codex.env, TERM="xterm-ghostty", TERM_PROGRAM="ghostty", COLORTERM="truecolor")
    for name in ("NO_COLOR", "TMUX", "SSH_TTY", "SSH_CONNECTION"):
        env.pop(name, None)
    env["CODEX_HOME"] = str(home / "codex home")

    def upload(slot):
        return f"\x1b_Ga=t,f=100,i={0x800000 + slot * 4096},".encode()

    with Terminal([binary], env, columns=60, rows=16, cell=(8, 16)) as t:
        t.see("Ask Codex")
        t.idle()
        assert b"\x1b_Ga=t" not in t.raw
        t.resize(80, 24)
        t.until(lambda s: upload(3) in t.raw)  # Rocky
        t.send("/pets dewey\r")
        t.until(lambda s: upload(1) in t.raw)  # Dewey
        assert not asked.exists()
        leave(t)
    with Terminal([binary, "--demo"], env, columns=100, rows=40, cell=(8, 16)) as t:
        t.see("Replay")
        t.until(lambda s: b"\x1b_Ga=t" in t.raw)
        assert not asked.exists(), "the demo started a download"
        t.send("\x03\x03")


SLOW_GIT = """#!/bin/sh
for arg do
    case "$arg" in {slow}) sleep {seconds};; esac
done
exec {git} "$@"
"""


def slow_git(home, slow, seconds):
    (home / "git").write_text(
        SLOW_GIT.format(slow=slow, seconds=seconds, git=shutil.which("git", path="/usr/bin:/bin"))
    )
    (home / "git").chmod(0o700)


def slow_folders(binary, home):
    """Typing goes on while Git looks at a folder or a new worktree, and quitting does not wait."""
    stay_there(home)
    repo, far = home / "app", home / "far"
    repo.mkdir(), far.mkdir()
    git(repo, "init", "-q")
    (repo / "a.txt").write_text("one\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "first")
    projects = {str(x): dict(trust_level="trusted") for x in (repo, far)}
    threads = {x: dict(turns=TALK) for x in ("main", "new1", "new2")}
    threads["other"] = dict(turns=[message("one", "Elsewhere")])
    codex = Codex(
        home,
        results={"config/read": dict(config=dict(projects=projects))},
        threads=threads,
        cwd={x: str(repo) for x in ("main", "other")},
    )

    def records():
        found = [x.read_text() for x in repo.glob(".git/worktrees/*/codex-thread.json")]
        # One can be read while it is still being written.
        return [json.loads(x)["ownerThreadId"] for x in found if x.rstrip().endswith("}")]

    def types(t, done):
        """Type until `done`, and return the longest wait for a letter."""
        slowest, text = 0, ""
        while not done():
            text += "abcdefghij"[len(text) % 10]
            start = time.monotonic()
            t.send(text[-1])
            t.until(lambda s, text=text: text in s, timeout=10)
            slowest = max(slowest, time.monotonic() - start)
            assert len(text) < 60, "nothing happened"
            # Long enough for a busy machine, before the text would wrap.
            time.sleep(0.25)
        return slowest

    with Terminal([binary, "resume", "main"], codex.env, columns=120, rows=34) as t:
        t.see("Reply to Third")
        t.idle()
        # Whose worktree it is has its own file, and only that lookup is slow.
        slow_git(home, "codex-thread.json", 1.5)
        t.send("/worktree\r")
        t.see("Continue this conversation")
        t.send("\r")
        t.until(lambda s: codex.calls("thread/fork"), timeout=15)
        slowest = types(t, records)
        assert slowest < 0.8, f"a letter took {slowest:.1f} s during the worktree"
        assert records() == ["new1"], records()
        t.send("\x03")
        t.idle()
        # An answer that comes after a switch belongs to the conversation that asked.
        t.send("/worktree\r")
        t.see("Continue this conversation")
        t.send("\r")
        t.see("Creating a worktree")
        t.send("/resume other\r")
        t.see("Reply to Elsewhere")
        t.until(lambda s: len(list(home.glob("worktrees/*/app/a.txt"))) == 2, timeout=15)
        time.sleep(2)
        t.idle()
        assert "The new worktree is ready" not in t.screen() and records() == ["new1"], t.screen()
        # Whether the folder is trusted is looked up first.
        slow_git(home, "--git-common-dir", 1.5)
        t.send("/worktree\r")
        t.see("Continue this conversation")
        t.send("\r")
        slowest = types(t, lambda: len(list(home.glob("worktrees/*/app/a.txt"))) == 3)
        assert slowest < 0.8, f"a letter took {slowest:.1f} s before the worktree"
        t.see("The new worktree is ready")
        t.send("\x03")
        t.idle()
        slow_git(home, "rev-parse", 1.2)
        t.send(f"/cd {far}\r")
        started = len(codex.calls("thread/fork"))
        slowest = types(t, lambda: len(codex.calls("thread/fork")) > started)
        assert slowest < 0.8, f"a letter took {slowest:.1f} s during the folder"
        assert codex.calls("thread/fork")[-1] == dict(copied(far), threadId="other"), codex.calls("thread/fork")
        t.idle()
        t.send("\x03")
        t.idle()
        t.send(f"/cd {repo}\r")
        time.sleep(0.3)
        start = time.monotonic()
        leave(t)
        while t.process.poll() is None and time.monotonic() - start < 5:
            t.drain()
        assert time.monotonic() - start < 1, "quitting waited for Git"


TESTS = [ctrl_j_after_paste, new_line_key, leave_vim, own_editor, check_again, unseen_pet, slow_folders]


def run(binary, test):
    with tempfile.TemporaryDirectory() as home:
        try:
            test(binary, Path(home).resolve())
            return f"PASS  {test.__doc__.splitlines()[0]}", True
        except BaseException:  # noqa: BLE001 - every failure is printed
            return f"FAIL  {test.__name__}\n{traceback.format_exc()}", False


if __name__ == "__main__":
    binary = str(Path(sys.argv[1]).resolve())
    chosen = [f for f in TESTS if len(sys.argv) < 3 or f.__name__ in sys.argv[2:]]
    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(lambda f: run(binary, f), chosen))
    for text, _ in results:
        print(text)
    sys.exit(not all(ok for _, ok in results))

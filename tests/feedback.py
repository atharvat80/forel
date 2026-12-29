"""End-to-end feedback and revision tests against the scripted app-server."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from host import Terminal


def exercise(binary, root):
    codex = Path(root) / "codex"
    shutil.copyfile(Path(__file__).with_name("fake_codex.py"), codex)
    codex.chmod(0o700)
    path = Path(root) / "config.json"
    env = dict(
        os.environ,
        PATH=root + os.pathsep + os.environ["PATH"],
        CODEX_HOME=root,
        FOREL_CONFIG=str(path),
        TRANSCRIPT=root + "/calls",
    )

    def turns():
        return [
            p["params"]
            for p in map(json.loads, Path(env["TRANSCRIPT"]).read_text().splitlines())
            if p.get("method") == "turn/start"
        ]

    def stored():
        return json.loads(Path(str(path) + ".plan-thread-1").read_text())

    with Terminal([binary], env, columns=117, rows=34) as t:
        t.idle()
        t.send("/plan\r")
        t.see("Describe your plan")
        assert not turns()
        t.send("propose a fix\r")
        t.see("Working proposal")
        t.see("Plan ready", absent="Working proposal")
        # Edit now starts at the selected source row. Select all to replace
        # the original two-line proposal, then preview from the insertion point.
        t.send("\x18pe\x1b[97;9u# Revised plan\r- Read code\x10")
        t.see("Plan preview")
        t.send("\x10")
        t.see("Edit plan")
        t.send("\x13")
        t.see("Your revision")
        t.send("\x1b[HcKeep scope small\r")
        t.see("Comment saved")
        t.send("jjcLeave this out\r")
        t.see("Comments 2")
        t.send("f ")
        t.see("1 selected")
        t.send("iPrioritize correctness\r")
        t.see("Instructions added")
        t.see("Send comment")
        t.send("s")
        assert len(turns()) == 1
        t.send("\x18c")
        # An amended plan is announced and never streams in full again.
        t.see("Updating…", absent="Working proposal")
        t.idle(absent="Updating…")
        params = turns()[-1]
        assert params["collaborationMode"]["mode"] == "plan"
        text = params["input"][0]["text"]
        assert "Revised plan" in text and "Leave this out" not in text and "Prioritize correctness" in text
        assert len(turns()) == 2
        assert [c["resolved"] for c in stored()["comments"]] == [True, False]
        t.send("freeform another idea\r")
        t.see("Use as plan")
        assert turns()[-1]["collaborationMode"]["mode"] == "plan"
        t.send("\x18p")
        t.see("a Implement")
        t.send("v")
        t.see("Plan versions")
        t.send("\x1b")
        t.see("Try a test first.", absent="Plan versions")
        t.send("\x1b")
        t.see("what to change")
        t.send("/code\r")
        t.see("Ask Codex", absent="what to change")
        t.send("patch\r")
        t.see("Changed 1 file")
        t.idle(absent="Working")
        assert turns()[-1]["collaborationMode"]["mode"] == "default"
        t.send("\x18d")
        screen = t.see("+ new value")
        row = next(i for i, line in enumerate(screen.splitlines()) if "+ new value" in line)
        t.click(screen.splitlines()[row].index("+ new value"), row)
        t.send("c")
        t.see("app.ts:1 (new)")
        t.send("reject feedback\r")
        t.see("Comment saved")
        t.see("Send comment")
        t.send("\x1b[13;5u")
        t.see("Failed feedback")
        assert "app.ts:1 (new)" in turns()[-1]["input"][0]["text"]
        assert "Prioritize correctness" not in turns()[-1]["input"][0]["text"]
        assert not stored()["comments"][-1]["resolved"]
        t.send("/comments\r")
        t.see("reject feedback")
        t.send("e\x15Handle empty input\r")
        t.see("Handle empty input", absent="reject feedback")
        t.send("\x1b")
        t.see("Ask Codex")
        t.send("/plan\r")
        t.see("Describe your plan")
        t.send("/comments\r")
        t.see("Handle empty input")
        t.send("\x18c")
        # An amended plan is announced and never streams in full again.
        t.see("Updating…", absent="Working proposal")
        t.idle(absent="Updating…")
        assert turns()[-1]["collaborationMode"]["mode"] == "plan"
        assert "Handle empty input" in turns()[-1]["input"][0]["text"]
        t.send("\x11")

    with Terminal([binary], env, columns=100, rows=30) as t:
        t.idle()
        t.see("Revised plan")
        t.send("/comments\r")
        t.see("Leave this out")
        assert "Handle empty input" in t.screen()
        t.send("\x11")
    repo = Path(root, "project")
    repo.mkdir()
    with Terminal([binary], dict(env, TEST_REPO=str(repo)), columns=100, rows=30) as t:
        t.idle()
        t.see("what to change")
        t.send("/diff\r")
        t.see("Could not read working tree", absent="No changes")
        t.send("j")
        t.see("r Retry", absent="No changes")

        # Verify an actual clean tree separately from the error state.
        def git(*args):
            subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)

        git("init")
        sample = repo / "retry.py"
        sample.write_text("return old_value\n")
        git("add", "retry.py")
        git(
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-m",
            "initial",
        )
        t.send("r")
        t.see("No changes", absent="Could not read")
        git("checkout", "-b", "updated-branch")
        (repo / "new file.py").write_text("untracked change\n")
        (repo / ".git" / "info" / "exclude").write_text("ignore-me\n")
        (repo / "ignore-me").write_text("never display\n")
        t.send("r")
        t.see("+ untracked change")
        t.send("\x1b")
        t.see("updated-branch")
        t.send("/diff\r")
        t.see("+ untracked change", absent="Loading")
        assert "never display" not in t.screen()
        large = repo / "large.py"
        with large.open("wb") as sparse:
            sparse.truncate(5 * 1024 * 1024)
        t.send("r")
        t.see("Incomplete diff")
        t.see("+ untracked change")
        large.unlink()
        sample.write_text("staged only\n")
        git("add", "retry.py")
        sample.write_text("return old_value\n")
        t.send("r")
        t.see("+ staged only")
        t.see("- staged only")
        t.see("Unstaged  retry.py")
        t.see("Staged  retry.py")
        t.see("Untracked  new file.py")
        git("restore", "--staged", "retry.py")
        sample.write_text("return new_value\n")
        t.send("r")
        screen = t.see("+ return new_value")
        t.send("c")
        t.see("Choose a section or patch line")
        row = next(i for i, line in enumerate(screen.splitlines()) if "+ return new_value" in line)
        t.click(screen.splitlines()[row].index("+ return new_value"), row)
        t.send("c")
        t.see("retry.py:1 (new)")
        t.send("Use the saved cursor\r")
        t.see("Comment saved")
        sample.write_text("return another_value\n")
        before = len(turns())
        # Send reads the file again, and what it finds is not what the comment is about.
        t.send("\x18c")
        t.see("The line has changed")
        screen = t.see("+ return another_value")
        t.send("f")
        t.see("Outdated")
        t.send("\x1b")
        t.see("+ return another_value")
        # Comments had the tree read again. A line can be chosen after that.
        time.sleep(0.5)
        row = next(i for i, line in enumerate(screen.splitlines()) if "+ return another_value" in line)
        t.click(screen.splitlines()[row].index("+ return another_value"), row)
        t.send("c")
        t.see("↵ Save")
        t.send("Name it\r")
        t.see("Comment saved")
        assert len(turns()) == before
        t.send("\x1b[13;5u")
        t.until(lambda s: len(turns()) == before + 1)
        text = turns()[-1]["input"][0]["text"]
        assert "Name it" in text and "+return another_value" in text and "Use the saved cursor" not in text
        t.see("Plan ready", absent="Working")
        t.send("\x11")
    legacy = Path(root, "legacy.json")
    old = Path(str(legacy) + ".plan-thread-1")
    old.write_text(json.dumps("Legacy user revision"))
    restored = dict(env, TEST_HISTORY="yes", FOREL_CONFIG=str(legacy))
    with Terminal([binary], restored, columns=108, rows=30) as t:
        t.idle()
        t.see("Legacy user revision")
        t.send("\x1b[5~")
        t.see("Original requirements")
        t.send("/diff turn\r")
        t.see("Recorded changes (partial)")
        t.see("state.blood")
        t.see("+second")
        t.send("\x1b")
        t.see("Ask Codex")
        t.send("\x18pv\x1b[B\r")
        t.see("New requirements")
        t.send("e\x1b[F\x15Updated local copy\x13")
        t.see("Your revision")
        t.send("\x11")
    saved = json.loads(old.read_text())
    assert [r["text"] for r in saved["revisions"]] == ["Legacy user revision", "Updated local copy"]
    assert all(r["key"] == "plan/work/p" for r in saved["revisions"])
    with Terminal([binary], restored, columns=108, rows=32) as t:
        t.see("Updated local copy")
        before = len(turns())
        t.send("\x18p\x01\x1b[97;9u\x1b[97;3u\x1b[97;1:2u")
        t.see("a Implement")
        assert len(turns()) == before
        t.send("eXYZ\x10")
        t.see("XYZUpdated local copy")
        t.send("\x03")
        t.see("Discard edits?")
        t.send("\x1b[B\r")
        t.see("a Implement", absent="XYZ")
        t.send("a")
        t.see("Implement this plan")
        t.idle(absent="Working")
        t.send("\x1b[5~")
        t.see("Plan  Submitted")
        assert len(turns()) == before + 1
        assert turns()[-1]["input"][0]["text"] == "Implement the following plan:\n\nUpdated local copy"
        t.send("\x11")
    with Terminal([binary], restored, columns=108, rows=32) as t:
        t.see("Plan  Submitted")
        t.send("\x18p")
        t.see("Updated local copy")
        t.see("Read-only", absent="e Edit")
        t.send("v\r")
        t.see("Read-only", absent="a Implement")
        t.send("\x11")
    print("PASS  submitted revision remains read-only after resume")
    print("PASS  resumed partial diff, repeated item IDs and legacy revision migration")
    print("PASS  working-tree errors, refresh, line comments and stale patch detection")
    print("PASS  persistent planning, draft preview, comments, selected feedback, retries and local restore")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        exercise(str(Path(sys.argv[1]).resolve()), root)

"""Check that slow, empty and failed discovery stay local and cancellable."""

import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

from host import Terminal


def exercise(binary):
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        codex = home / "codex"
        shutil.copyfile(Path(__file__).with_name("fake_codex.py"), codex)
        codex.chmod(0o700)
        (home / "python3").symlink_to(sys.executable)
        prefs = home / "prefs"
        prefs.write_text(json.dumps(dict(version=2, values=["finder=Git", "spell=Off"])))
        env = dict(
            os.environ,
            PATH=tmp,
            HOME=tmp,
            FOREL_CONFIG=str(prefs),
            TEST_REPO=tmp,
            TRANSCRIPT=tmp + "/requests",
            CODEX_HOME=tmp,
        )
        git = home / "git"
        git.write_text("""#!/bin/sh
case "$1" in
    branch) echo fixture-branch ;;
    ls-files)
        echo read >> calls
        if [ -e slow ]; then /bin/sleep 1.5; fi
        if [ -e fail ]; then exit 1; fi
        if [ -e found ]; then printf 'a.txt\\000b.txt\\000'; fi ;;
    *) exit 1 ;;
esac
""")
        git.chmod(0o700)
        (home / "slow").touch()
        with Terminal([binary], env, columns=100, rows=26) as t:
            t.see("fixture-branch")
            start = time.monotonic()
            t.send("/mention\r")
            t.see("Loading…", timeout=1)
            t.send("\x1b")
            t.see("Ask Codex", absent="Files", timeout=1)
            elapsed = time.monotonic() - start
            assert elapsed < 1.5, elapsed
            (home / "slow").unlink()
            (home / "fail").touch()
            t.send("/mention\r")
            t.see("File search failed")
            (home / "fail").unlink()
            t.send("\x12")
            t.see("No files")
            reads = (home / "calls").read_text()
            t.send("\x1b")
            t.see("Ask Codex", absent="Files")
            for text in ("@", "a", "b"):
                t.send(text)
                t.drain(0.15)
            t.see("@ab")
            assert (home / "calls").read_text() == reads
            (home / "found").touch()
            t.send("\x03/mention\r")
            t.see("b.txt")
            t.send("\x1b[B\r")
            t.see("@b.txt")
            t.send("\x03\x11")
        assert "turn/start" not in (home / "requests").read_text()
    print(f"PASS  slow finder dismissed in {elapsed * 1000:.0f} ms, empty cache, failure, retry and file insertion")


if __name__ == "__main__":
    exercise(str(Path(sys.argv[1]).resolve()))

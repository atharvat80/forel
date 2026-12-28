"""Check that a linked file opens in the window, and when it goes to the editor instead."""

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from host import Terminal


def link_place(screen, text):
    # The title and the prompt repeat it. The reply comes last.
    for y, row in reversed(list(enumerate(screen.split("\n")))):
        if text in row:
            return row.index(text) + 2, y
    raise AssertionError(f"No {text!r} on screen\n{screen}")


def exercise(binary, show=False):
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(os.path.realpath(tmp))
        codex = home / "codex"
        shutil.copyfile(Path(__file__).with_name("fake_codex.py"), codex)
        codex.chmod(0o700)
        (home / "python3").symlink_to(sys.executable)
        # Stands in for an editor that needs the terminal. It only notes how it was called.
        editor = home / "fake editor"
        editor.write_text(
            '#!/bin/sh\nfor arg in "$@"; do printf "%s\\n" "$arg" >> "$CALLS"; done\necho end >> "$CALLS"\n'
        )
        editor.chmod(0o700)
        calls = home / "calls"
        (home / "src").mkdir()
        (home / "src" / "client.ts").write_text(
            "".join(
                f"export function step{i}(input: string): number {{ return {i} }} // step {i}\n" for i in range(1, 121)
            )
        )
        (home / "big.log").write_text("line\n" * 120000)
        (home / "tool.bin").write_bytes(b"\x7fELF\x00\x01\x02\x03" * 64)
        prefs = home / "prefs"
        named = f"'{editor}' --line {{line}} {{file}}"
        prefs.write_text(
            json.dumps(dict(version=3, values=["finder=Git", "spell=Off", "panes=Chat only", f"editor={named}"]))
        )
        env = dict(
            os.environ,
            PATH=str(home),
            HOME=str(home),
            FOREL_CONFIG=str(prefs),
            TEST_REPO=str(home),
            TRANSCRIPT=str(home / "requests"),
            CODEX_HOME=str(home),
            CALLS=str(calls),
            # Neither may ever be reached: the named editor counts first.
            VISUAL="/nonexistent/visual",
            EDITOR="/nonexistent/editor",
        )
        with Terminal([binary], env, columns=108, rows=26) as t:
            t.idle()
            t.send("See src/client.ts:47 and big.log and tool.bin\r")
            t.see("Done")
            screen = t.idle()
            # A click on the link opens the file here, at its line.
            t.click(*link_place(screen, "src/client.ts:47"))
            screen = t.see("47 / 120")
            assert (
                "‹ Back  src/client.ts " in screen and "Open in editor" in screen and "Click to open" not in screen
            ), screen
            assert "step47(input" in screen and "step41(input" in screen and not calls.exists(), screen
            if show:
                print(screen)
            t.send("jj")
            t.see("49 / 120")
            # The editor gets the terminal, the file and the line the cursor is on.
            t.send("e")
            t.until(lambda s: calls.exists() and calls.read_text().endswith("end\n"))
            assert calls.read_text() == f"--line\n49\n{home}/src/client.ts\nend\n", calls.read_text()
            calls.unlink()
            # Afterwards the preview is where it was, and Esc leaves it.
            t.see("49 / 120")
            t.send("\x1b")
            screen = t.idle(absent="Open in editor")
            assert "src/client.ts:47" in screen, screen
            # The list of links opens the same preview.
            t.send("\x18l")
            t.see("Links")
            t.send("client")
            t.send("\r")
            t.see("47 / 120")
            t.send("q")
            t.idle(absent="Open in editor")
            # A file that is too large, or not text, goes to the editor and says why.
            t.click(*link_place(t.screen(), "big.log"))
            t.until(lambda s: calls.exists() and calls.read_text().endswith("end\n"))
            assert calls.read_text() == f"--line\n1\n{home}/big.log\nend\n", calls.read_text()
            calls.unlink()
            t.see("Too large to preview. Opened in your editor.", absent="Open in editor")
            t.click(*link_place(t.screen(), "tool.bin"))
            t.until(lambda s: calls.exists() and calls.read_text().endswith("end\n"))
            calls.unlink()
            t.see("Not a text file, so no preview. Opened in your editor.", absent="Open in editor")
            # With the setting on Editor nothing opens here.
            t.send("/settings\r")
            t.see("Settings")
            t.send("Open files")
            t.see("Preview")
            t.send("\r\r")
            t.see("Editor")
            t.send("\x1b")
            # The label of the link under the pointer covers the footer.
            screen = t.see("Ask Codex", absent="Open files")
            t.until(lambda s: "openFiles=Editor" in prefs.read_text())
            t.click(*link_place(screen, "src/client.ts:47"))
            t.until(lambda s: calls.exists() and calls.read_text().endswith("end\n"))
            assert calls.read_text() == f"--line\n47\n{home}/src/client.ts\nend\n", calls.read_text()
            t.see("Ask Codex", absent="Open in editor")
            t.send("\x03\x11")
    print("PASS  preview by click and from Links, editor from the preview, large and binary files, Editor setting")


if __name__ == "__main__":
    exercise(str(Path(sys.argv[1]).resolve()), "--show" in sys.argv)

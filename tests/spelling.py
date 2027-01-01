"""Exercise both editors, the background spelling worker and its word lists without a Codex session."""

import concurrent.futures
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

from host import Terminal

LISTS = Path(__file__).resolve().parent.parent / "packages/terminal/words"


def ask(binary, *requests, env=None):
    """Send each request to one worker and return its answers."""
    result = subprocess.run(
        [binary, "--spell-worker"],
        input="".join(json.dumps(r) + "\n" for r in requests),
        capture_output=True,
        text=True,
        timeout=15,
        check=True,
        env=env,
    )
    return [json.loads(line) for line in result.stdout.splitlines()]


def look(text, language=""):
    return dict(op="check", text=text, language=language)


def words(report):
    return [e["word"] for e in report["issues"]]


def script(path, body):
    path.write_text(body)
    path.chmod(0o700)


def check(binary, native=False):
    sample = "The tools pane is a bit redundant, we cna remove teh code. café ocmpact"
    sentence = "Café 🚀. This is is a test. I have a apple. We was fixing teh bug."
    terms = "Refactor the async tokenizer, then restart nginx with kubectl and update the npm lockfile."
    contractions = "It doesn't work and isn’t ready, but we can't wait and they'll dont care."
    mixed = "Bitte prüfe den Code und behebe den Fehlr in der Datei.\nThen run teh tests again for me, please."
    report, grammar, known, short, both = ask(
        binary, look(sample), look(sentence), look(terms), look(contractions), look(mixed)
    )
    if native:
        assert report["source"] == "AppKit", report
    if report["source"] == "Unavailable":
        print("SKIP  system spelling and local dictionary unavailable")
        return
    issues = {e["word"]: e for e in report["issues"]}
    assert "tools" not in issues, report
    pairs = [("cna", "can"), ("teh", "the"), ("ocmpact", "compact")]
    for word, _ in pairs:
        assert issues[word]["offset"] == sample.encode().index(word.encode())
    guesses = ask(
        binary, *[dict(op="suggest", text=sample, offset=issues[w]["offset"], length=len(w)) for w, _ in pairs]
    )
    for (word, replacement), answer in zip(pairs, guesses):
        found = issues[word]["guesses"] if issues[word]["ready"] else answer["issues"][0]["guesses"]
        assert replacement in found, (word, found)
    assert not words(known), known
    assert words(short) == ["dont"], short
    for issue in grammar["issues"]:
        assert sentence.encode()[issue["offset"] :].startswith(issue["word"].encode()), issue
    # Grammar comes from AppKit alone.
    appkit = report["source"] == "AppKit"
    if appkit:
        assert any(x["grammar"] and "is" in x["guesses"] and x["message"] for x in grammar["issues"]), grammar
        assert any("an" in x["guesses"] for x in grammar["issues"]), grammar
        assert words(both) == ["Fehlr", "teh"], both
        # Either English will do until somebody chooses one.
        us, gb, installed = ask(
            binary,
            look("The rumor about the rumour"),
            look("The rumor about the rumour", "en_GB"),
            dict(op="languages"),
        )
        assert not words(us) and words(gb) == ["rumor"], (us, gb)
        assert any(x["code"].startswith("en") for x in installed["languages"]), installed
        # These are misspelled in every language that this Mac knows.
        assert words(ask(binary, look("This is a sentense with many erors in it."))[0]) == ["sentense", "erors"]
    with tempfile.TemporaryDirectory() as home:
        env = dict(os.environ, FOREL_CONFIG=home + "/settings.json", TERM="xterm-256color", COLORTERM="truecolor")
        with Terminal([binary, "--demo"], env, columns=108, rows=26) as t:
            t.see("Replay")
            t.send("/spell\r")
            t.see("› /spell", absent="Tab Complete")
            t.send("teh\r")
            t.see(OPEN)
            t.send("\x1b")
            t.see("› teh", absent=OPEN)
            t.send("\x03")
            t.see("Ask Codex")
            t.send("we cna fix teh code")
            t.see("we cna fix")
            limit = time.monotonic() + 5
            while not re.search(rb"\x1b\[[0-9;:]*4(?::3)?(?:;[0-9;:]*)?mcna", t.raw) and time.monotonic() < limit:
                t.drain()
            assert re.search(rb"\x1b\[[0-9;:]*4(?::3)?(?:;[0-9;:]*)?mcna", t.raw), t.raw[-420:]
            line = next((i, r) for i, r in enumerate(t.screen().splitlines()) if "we cna" in r)
            t.click(line[1].index("cna"), line[0])
            screen = t.see(OPEN)
            # The draft stays in view, right below the list.
            assert "we cna fix teh code" in screen, screen
            choose(t, "can")
            t.see("we can fix teh code", absent=OPEN)
            t.send("\x07")
            choose(t, "the")
            t.see("we can fix the code", absent=OPEN)
            t.send("\x1a")
            t.see("we can fix teh code")
            t.send("\x07")
            # A letter goes to the word itself.
            t.see(OPEN)
            t.send("m")
            t.see("we can fix tehm code", absent=OPEN)
            t.send("\x7f\x07")
            choose(t, "Ignore…", "This session")
            t.see("we can", absent=OPEN)
            t.send("\x07")
            t.see("No spelling or grammar issues")
            t.send("\x18pe\x15ocmpact\x07")
            choose(t, "compact")
            t.see("compact", absent=OPEN)
            t.send("\x13")
            t.see("Your revision")
            t.send("\x1b")
            t.see("we can fix teh code")
            # A review goes on by itself and says how far it is.
            t.send("\x15one ocmpact two anwser three ocmpact\x07")
            t.see("1 of 3")
            choose(t, "Fix all 2")
            t.see("3 of 3")
            choose(t, "answer")
            t.see("one compact two answer three compact", absent=OPEN)
            if appkit:
                t.send("\x03")
                t.see("Ask Codex")
                t.send("This is is a test.\x07")
                t.see(OPEN)
                for cols, rows in [(36, 13), (80, 24), (108, 26), (120, 36), (160, 48), (108, 26)]:
                    t.resize(cols, rows)
                    # A tall frame can span multiple PTY reads.
                    t.until(
                        lambda screen: all(
                            part in screen for part in ("Ignore…", "↵ Fix", OPEN, "Esc", "This is is a test.")
                        )
                    )
                t.send("\r")
                t.see("This is a test.", absent=OPEN)
                t.send("\x1a")
                t.see("This is is a test.")
                # Use the same article correction that the AppKit check above requires.
                t.send("\x18pcI have a apple.\x07")
                t.see(OPEN)
                t.send("\r")
                t.see("I have an apple.", absent=OPEN)
                # A second Enter right away was meant for the list.
                time.sleep(0.6)
                t.send("\r")
                t.see("Comment saved")
            t.send("\x11")
            t.see("Quit workspace?")
            t.send("\x1b[B\r")
    print(
        "PASS ",
        report["source"],
        "spelling and grammar, Unicode ranges, languages, developer terms, reviews, undo, plan and comment edits",
    )


OPEN = "Tab Skip"


def choose(t, *labels):
    """Move down to a row of the list beside the word and take it."""
    for label in labels:

        def chosen():
            """The selected row, and whether it is the one."""
            rows = t.screen().splitlines()
            keys = next((i for i, row in enumerate(rows) if OPEN in row), 0)
            x = rows[keys].find("↵")
            for row in reversed(rows[:keys]):
                if x >= 2 and row[x - 2 : x - 1] == "›":
                    return row[x:]
            return ""

        t.see(label)
        t.see(OPEN, absent="Finding suggestions")
        for _ in range(8):
            now = chosen()
            if now.startswith(label):
                break
            t.send("\x1b[B")
            t.until(lambda _, before=now: chosen() not in ("", before))
        assert chosen().startswith(label), (label, t.screen())
        t.send("\r")
        if label == "Ignore…":
            t.see("This session")


HELPER = """#!{python}
import json, sys
calls = open({log!r}, "a")
for n, line in enumerate(sys.stdin):
    r = json.loads(line)
    print(json.dumps(r), file=calls, flush=True)
    found = []
    if r["op"] == "check":
        at = r["text"].find("zorp")
        while at >= 0:
            found.append(dict(word="zorp", offset=at, guesses=[], grammar=False, ready=False, message=""))
            at = r["text"].find("zorp", at+1)
    if r["op"] == "suggest":
        found = [dict(word="zorp", offset=r["offset"], guesses=["corp"], grammar=False, ready=True, message="")]
    print(json.dumps(dict(source="AppKit", issues=found)), flush=True)
    if n == 1:
        sys.exit(1)
"""


def session(home, helper=True):
    """The app with a scripted Codex, in a folder of its own."""
    app = home / "app"
    app.mkdir()
    shutil.copy2(sys.argv[1], app / "forel")
    shutil.copytree(LISTS, app / "forel-words")
    if helper:
        script(app / "forel-spell", HELPER.format(python=sys.executable, log=str(home / "asked")))
    shutil.copyfile(Path(__file__).with_name("composer.py"), home / "codex")
    (home / "codex").chmod(0o700)
    (home / "python3").symlink_to(sys.executable)
    env = dict(
        os.environ,
        PATH=f"{home}:/usr/bin:/bin",
        HOME=str(home),
        CODEX_HOME=str(home),
        FOREL_CONFIG=str(home / "prefs"),
        TRANSCRIPT=str(home / "calls"),
    )
    (home / "prefs").write_text(json.dumps(dict(version=3, values=["pet=Off", "panes=Chat only"])))
    return str(app / "forel"), env


def saved():
    """A stand-in for the macOS helper, so no test word reaches the real dictionary."""
    if sys.platform != "darwin":
        return
    with tempfile.TemporaryDirectory() as root:
        home = Path(root).resolve()
        binary, env = session(home)
        # The helper quits after two answers. Nobody notices.
        for report in ask(binary, *[look(f"a zorp {n}") for n in range(7)], env=env):
            assert report["source"] == "AppKit" and words(report) == ["zorp"], report
        with Terminal([binary, "--demo"], env, columns=100, rows=30) as t:
            t.see("Replay")
            t.send("a zorp b zorp c\x07")
            t.see("1 of 2")
            choose(t, "Ignore…", "Add to dictionary")
            t.see("Checked everything")
            end = time.monotonic() + 5
            while '"learn"' not in (home / "asked").read_text() and time.monotonic() < end:
                t.drain()
            t.send("\x03\x11")
        learned = [r for r in map(json.loads, (home / "asked").read_text().splitlines()) if r["op"] == "learn"]
        assert [r["text"] for r in learned] == ["zorp"], learned
        for ignored in (False, True):
            with Terminal([binary], env, columns=100, rows=30) as t:
                t.see("fixture")
                t.send("a zorp b\x07")
                if ignored:
                    t.see("No spelling or grammar issues")
                else:
                    choose(t, "Ignore…", "This project")
                    t.see("Checked everything")
                    end = time.monotonic() + 5
                    while not (home / "prefs.dictionary").exists() and time.monotonic() < end:
                        t.drain()
                t.send("\x03\x03\x03")
        own = json.loads((home / "prefs.dictionary").read_text())
        assert [p["words"] for p in own["projects"]] == [["zorp"]] and not own["words"], own
        # Without its helper the app still checks, with the plain word list.
        (Path(binary).parent / "forel-spell").unlink()
        assert ask(binary, look("teh"), env=env)[0]["source"] in ("Dictionary", "Unavailable")
    print("PASS  helper restarts, the shared dictionary and words ignored in one project")


class Lists(http.server.BaseHTTPRequestHandler):
    """A small copy of the part of GitHub that serves the lists."""

    protocol_version = "HTTP/1.1"
    mode, seen = "good", []

    def do_GET(self):
        tag = '"v1"' if self.mode != "newer" else '"v2"'
        self.seen.append((self.path, self.headers.get("If-None-Match"), dict(self.headers)))
        name = {"terms.txt": "git", "docker-words.txt": "docker", "tools.txt": "npm-tools"}.get(
            self.path.split("/")[-1]
        )
        body = (LISTS / f"{name or self.path.split('/')[-1][:-4]}.txt").read_bytes() + b"zorp\n"
        status = 200
        if self.mode == "newer":
            body += b"quuxly\n"
        elif self.mode == "page":
            body = b"<html><body>Something went wrong</body></html>\n" * 20
        elif self.mode == "short":
            body = body[: body.index(b"\n", len(body) // 5) + 1]
        elif self.mode == "huge":
            body = b"zorp zorp zorp\n" * 60000
        elif self.mode == "gone":
            status, body = 404, b"404: Not Found"
        if status == 200 and self.headers.get("If-None-Match") == tag:
            status, body = 304, b""
        self.send_response(status)
        self.send_header("ETag", tag)
        if status != 304:
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass

    def log_message(self, *_):
        pass


def updates():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Lists)
    # Curl hangs up on a list that is too large.
    server.handle_error = lambda *_: None
    threading.Thread(target=server.serve_forever, daemon=True).start()
    curl = shutil.which("curl")
    with tempfile.TemporaryDirectory() as root:
        home = Path(root).resolve()
        binary, env = session(home, helper=False)
        # The real curl, sent to this server instead.
        script(
            home / "curl",
            f"""#!{sys.executable}
import os, sys
args = [a.replace("https://raw.githubusercontent.com", "http://127.0.0.1:{server.server_port}") for a in sys.argv[1:]]
assert any("127.0.0.1" in a for a in args) and "=https" in args
os.execv({curl!r}, [{curl!r}]+["=http" if a == "=https" else a for a in args])
""",
        )
        cache = home / "prefs.words"
        state = cache / "state.json"

        def run(mode, days, new=False):
            Lists.mode = mode
            Lists.seen.clear()
            if state.exists():
                state.write_text(json.dumps(dict(next=0)))
            before = {p.name: p.read_bytes() for p in cache.glob("*.txt")}
            result = subprocess.run(
                [binary, "--words-worker"], env=env, capture_output=True, text=True, timeout=30, check=True
            )
            assert result.stdout == ("new\n" if new else ""), (mode, result)
            wait = json.loads(state.read_text())["next"] - time.time()
            assert abs(wait - days * 86400) < 60, (mode, wait)
            after = {p.name: p.read_bytes() for p in cache.glob("*.txt")}
            assert new or after == before, mode
            return after

        known = lambda: words(ask(binary, look("The zorp and quuxly"), env=env)[0])
        assert known() == ["zorp", "quuxly"]
        first = run("good", 7, True)
        assert len(first) == len(list(LISTS.glob("*.txt"))) == len(Lists.seen)
        assert all(tag is None for _, tag, _ in Lists.seen)
        # The request has only what curl sends for any file.
        assert all(set(h) <= {"Host", "User-Agent", "Accept"} for _, _, h in Lists.seen), Lists.seen
        assert known() == ["quuxly"]
        run("good", 7)
        assert all(tag == '"v1"' for _, tag, _ in Lists.seen)
        for mode in ("page", "short", "huge", "gone"):
            # Pretend to have an older copy, or the server would say "unchanged".
            for path in cache.glob("*.txt"):
                path.write_bytes(path.read_bytes().replace(b'"v1"', b'"v0"', 1))
            run(mode, 1)
            assert len(Lists.seen) == len(first), mode
        run("newer", 7, True)
        assert known() == []
        # A second window finds the work done.
        Lists.seen.clear()
        subprocess.run([binary, "--words-worker"], env=env, timeout=30, check=True)
        assert not Lists.seen
        # The app does all that by itself, and uses the new list at once.
        shutil.rmtree(cache)
        cache.mkdir()
        state.write_text(json.dumps(dict(next=0)))
        with Terminal([binary], env, columns=100, rows=30) as t:
            t.see("fixture")
            t.send("a quuxly b\x07")
            t.see(OPEN)
            t.send("\x1b")
            end = time.monotonic() + 15
            while len(list(cache.glob("*.txt"))) < len(first) and time.monotonic() < end:
                t.drain()
            # The state is the last file to be written, and an idle window looks
            # five times a second.
            while json.loads(state.read_text())["next"] < time.time() + 6 * 86400 and time.monotonic() < end:
                t.drain()
            end = time.monotonic() + 1
            while time.monotonic() < end:
                t.drain()
            t.send(" c\x07")
            t.see("No spelling or grammar issues")
            t.send("\x03\x03\x03")
        # Off means no request.
        Lists.seen.clear()
        state.write_text(json.dumps(dict(next=0)))
        (home / "prefs").write_text(json.dumps(dict(version=3, values=["pet=Off", "wordUpdates=Off"])))
        with Terminal([binary], env, columns=100, rows=30) as t:
            t.see("fixture")
            t.send("a teh b\x07")
            t.see(OPEN)
            t.send("\x1b")
            time.sleep(0.5)
            t.drain()
            t.send("\x03\x03\x03")
        assert not Lists.seen
        server.shutdown()
        server.server_close()
        run("offline", 1)
    print("PASS  word lists: new, unchanged, malformed, short, oversized, missing, offline and off")


if __name__ == "__main__":
    # Each part has its own processes and folder.
    with concurrent.futures.ThreadPoolExecutor() as pool:
        parts = [pool.submit(check, sys.argv[1], "--native" in sys.argv), pool.submit(saved), pool.submit(updates)]
    failed = [part.exception() for part in parts if part.exception()]
    for error in failed:
        traceback.print_exception(type(error), error, error.__traceback__)
    sys.exit(1 if failed else 0)

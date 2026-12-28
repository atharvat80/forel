#!/usr/bin/env python3
"""File lists say where they come from, and builds and checks notice what changed."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

from host import Terminal

ROOT = Path(__file__).resolve().parents[1]


def git(folder, *args):
    quiet = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null")
    subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True, env=quiet)


def finder_scope(binary, home):
    """An empty answer from Git counts. The walker is only for folders Git can't answer for."""
    empty, ignored, plain, bare = (home / n for n in ("empty", "ignored", "plain", "no-git"))
    for folder in (empty, ignored, plain, bare):
        folder.mkdir()
    git(empty, "init", "-q")
    git(ignored, "init", "-q")
    (ignored / ".git/info/exclude").write_text("secret*\n")
    (ignored / "secret.txt").write_text("private")
    (plain / "notes.txt").write_text("plain")

    def find(folder, mode, path=os.environ["PATH"]):
        env = dict(os.environ, HOME=str(home), PATH=path)
        out = subprocess.check_output([binary, "--workspace-read", "files", str(folder), mode], env=env, timeout=10)
        got = json.loads(out)
        return sorted(n for n in got.get("text", "").split("\0") if n), got.get("issue", "")

    said = "No files. Git lists none here."
    for mode in ("Auto", "Git"):
        assert find(empty, mode) == ([], said)
        assert find(ignored, mode) == ([], said), "an ignored file must not turn up through the walker"
    # Not a repository, or no Git at all.
    assert find(plain, "Auto") == (["notes.txt"], "")
    assert find(plain, "Auto", str(bare)) == (["notes.txt"], "")
    assert find(plain, "Git") == find(plain, "Git", str(bare)) == ([], "File search failed")
    # A folder that only the walker answered for says nothing about Git.
    assert find(bare, "Auto") == find(bare, "Blood") == ([], "")
    assert find(plain, "Blood") == (["notes.txt"], "")
    assert find(empty, "Tracked") == ([], "")

    env = dict(os.environ, HOME=str(home), FOREL_CONFIG=str(home / "prefs"), CODEX_HOME=str(home))
    env["PATH"] = str(bare) + ":" + env["PATH"]
    fake = bare / "codex"
    fake.write_text(f'#!/bin/sh\nexec {sys.executable} {Path(__file__).with_name("fake_codex.py")} "$@"\n')
    fake.chmod(0o700)
    env.update(TEST_REPO=str(ignored), TRANSCRIPT=str(home / "requests"))
    with Terminal([binary], env, columns=100, rows=26) as t:
        t.idle()
        t.send("/mention\r")
        t.see(said)
        assert "secret" not in t.screen()
        t.send("\x1b")
        t.idle()
        t.send("\x11")


# A compiler for the build test. It writes down what it was asked to build and,
# like the real one, leaves an output alone that would not change.
FAKE_BLOOD = """#!/bin/sh
if [ "$1" = --version ]; then echo "blood NAME"; exit 0; fi
echo "$2" >> builds
now="NAME $(cat pkg/.revision)"
[ "$(cat "$4" 2>/dev/null)" = "$now" ] || echo "$now" > "$4"
"""
FAKE_CC = '#!/bin/sh\nfor out; do :; done\necho helper > "$out"\n'
PREPARE = "#!/bin/sh\nmkdir -p pkg\ncmp -s library pkg/.revision || cp library pkg/.revision\n"


def script(path, text):
    path.write_text(text)
    path.chmod(0o700)
    return path


def tree(folder):
    return {str(p.relative_to(folder)): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


def checkout(work):
    for name in ("apps", "packages", "assets/pets"):
        shutil.copytree(ROOT / name, work / name)
    for name in ("Makefile", "workspace.blood"):
        shutil.copy(ROOT / name, work / name)
    shutil.copytree(ROOT / "tools", work / "tools", ignore=shutil.ignore_patterns("prepare.sh", "__pycache__"))
    script(work / "tools/prepare.sh", PREPARE)
    (work / "library").write_text("one\n")
    old = time.time() - 3600
    for path in work.rglob("*"):
        os.utime(path, (old, old))
    return work


def incremental_build(binary, home):
    """What is up to date after a change is what a clean build would make."""
    work = checkout(home / "work")
    first = script(home / "first", FAKE_BLOOD.replace("NAME", "first"))
    second = script(home / "second", FAKE_BLOOD.replace("NAME", "second"))
    cc = script(home / "cc", FAKE_CC)
    aside = home / "aside"
    aside.mkdir()

    def build(blood=first, work=work):
        log = work / "builds"
        log.write_text("")
        argv = ["make", "build", f"BLOOD={blood}", f"CC={cc}"]
        done = subprocess.run(argv, check=False, cwd=work, capture_output=True, text=True, timeout=30)
        assert done.returncode == 0, done.stderr
        assert tree(work / ".build/forel-words") == tree(work / "packages/terminal/words"), "stale word lists"
        assert tree(work / ".build/forel-pets") == tree(work / "assets/pets"), "stale bundled pets"
        # Make may only see whole seconds, so let some time pass.
        for path in work.rglob("*"):
            os.utime(path, (path.stat().st_atime, path.stat().st_mtime - 10))
        return sorted(log.read_text().split())

    def later(path):
        path.write_text(path.read_text() + "\n")

    both = ["bfd.main", "forel.main"]
    assert build() == both
    assert build() == []
    later(work / "packages/workspace/find_tests.blood")
    assert build() == [], "only a test changed"
    assert build(second) == both, "another compiler"
    assert (work / ".build/forel").read_text() == (work / ".build/forel-finder").read_text() == "second one\n"
    assert build(second) == []
    script(second, FAKE_BLOOD.replace("NAME", "third"))
    assert build(second) == both, "the same path, another compiler"
    (work / "library").write_text("two\n")
    assert build(second) == both, "other libraries"
    # A staged list that is missing, a list that is gone from the source, one
    # that nobody put there and one that changed. `build` compares the folders.
    staged, words = work / ".build/forel-words", work / "packages/terminal/words"
    (staged / "npm.txt").rename(aside / "staged")
    assert build(second) == []
    (words / "npm.txt").rename(aside / "source")
    assert build(second) == []
    (staged / "extra.txt").write_text("stray")
    assert build(second) == []
    (words / "git.txt").write_text("other\n")
    assert build(second) == []
    later(work / "packages/workspace/find.blood")
    assert build(second) == ["forel.main"]
    assert build(second) == []

    clean = home / "clean"
    shutil.copytree(work, clean, ignore=shutil.ignore_patterns(".build", "pkg"))
    assert build(second, clean) == both
    for name in ("forel", "forel-finder"):
        assert (clean / ".build" / name).read_text() == (work / ".build" / name).read_text() == "third two\n"
    assert tree(clean / ".build/forel-words") == tree(staged)


def pinned_compiler(binary, home):
    """One place names the release, and only exactly that version is accepted."""
    pins = dict(re.findall(r"^blood_(\w+)=(\S+)$", (ROOT / "tools/blood.sh").read_text(), re.M))
    others = [ROOT / "Makefile", *(p for p in (ROOT / "tools").iterdir() if p.is_file() and p.name != "blood.sh")]
    for path in others:
        assert not [p for p in pins.values() if p in path.read_text()], path
    readme = (ROOT / "README.md").read_text()
    assert set(re.findall(r"\b0\.0\.\d+\b", readme)) == {pins["version"]}, "README names another version"

    work = checkout(home / "work")
    (work / "library").write_text(pins["revision"] + "\n")
    toolchain = work / ".build/toolchain"
    (toolchain / "std-store").mkdir(parents=True)
    (toolchain / "std-store/sysroot.k2").write_text("store")
    (toolchain / ".revision").write_text(pins["revision"] + "\n")

    def version(path, text):
        return script(path, f"#!/bin/sh\necho '{text}'\n")

    def bootstrap(**extra):
        env = {k: v for k, v in os.environ.items() if k not in ("BLOOD_ARCHIVE", "BLOOD_SEED")}
        env.update(BLOOD_SOURCE=str(home), **extra)
        done = subprocess.run(
            ["sh", "tools/bootstrap.sh"], check=False, cwd=work, env=env, capture_output=True, text=True, timeout=30
        )
        return done.returncode, done.stdout + done.stderr

    # The marker alone proves nothing, neither without a compiler nor with another one.
    code, said = bootstrap()
    assert code == 1 and "Run: make fetch" in said, said
    right = pins["version"]
    for text in (right.replace(".", "x"), right + "1", "", f"blood{right}"):
        version(toolchain / "blood", f"blood {text} (#1)")
        code, said = bootstrap()
        assert code == 1 and "Run: make fetch" in said, (text, said)
        code, said = bootstrap(BLOOD_SEED=str(toolchain / "blood"))
        assert code == 1 and "BLOOD_SEED is not Blood" in said, (text, said)
    # Releases since 0.0.24 leave out the first hash.
    for build in ("(#d1b78d0b, store vintage #1)", "(store vintage #1)"):
        version(toolchain / "blood", f"blood {right} {build}")
        code, said = bootstrap()
        assert code == 0 and said.strip().endswith(f"blood {right} {build}"), said
    # Nor is an archive used that is not the pinned one.
    (toolchain / ".revision").write_text("older\n")
    (home / "archive").write_text("not a release")
    code, said = bootstrap(BLOOD_ARCHIVE=str(home / "archive"))
    if os.uname().sysname == "Darwin" and os.uname().machine == "arm64":
        assert code == 1 and "Unexpected Blood archive" in said, said
    assert code == 1 and (toolchain / "blood").exists()


def lint_status(binary, home):
    """A linter that fails is a failure, whatever it printed."""
    work = checkout(home / "work")
    for text, code, fine in [
        ("ok: 0 lint findings", 0, True),
        ("ok: 0 lint findings", 1, False),
        ("ok: 0 lint findings", 139, False),
        ("advice: 1 lint finding", 0, False),
    ]:
        fake = script(home / "linter", f"#!/bin/sh\necho '{text}'\nexit {code}\n")
        done = subprocess.run(
            ["make", "lint-blood", f"BLOOD={fake}"], check=False, cwd=work, capture_output=True, text=True, timeout=30
        )
        assert (done.returncode == 0) == fine and text in done.stdout, (text, code, done)


def audit_checks(binary, home):
    """The audit reads what the program says of itself, and still checks it under -O."""
    good = json.loads(subprocess.check_output([binary, "--describe"], text=True, timeout=5))
    twice = dict(good, commands=good["commands"] + good["commands"][:1])
    named = dict(good, commands=good["commands"] + [dict(name="btw", alias="")])
    keyed = dict(good, preferences=good["preferences"] + good["preferences"][:1])
    for catalog, issue in [(good, ""), (twice, "duplicate catalog"), (named, "its own row"), (keyed, "preference key")]:
        code = "import json, sys, audit; audit.check_catalog(json.load(sys.stdin))"
        env = dict(os.environ, PYTHONPATH=str(ROOT / "tools"), PYTHONDONTWRITEBYTECODE="1")
        argv = [sys.executable, "-O", "-c", code]
        done = subprocess.run(
            argv, check=False, input=json.dumps(catalog), env=env, capture_output=True, text=True, timeout=10
        )
        assert (done.returncode != 0) == bool(issue) and issue in done.stderr, (issue, done)


def snapshot_profiles(binary, home):
    """A snapshot names what its terminal can do, so the terminal it is taken in does not matter."""
    plain = dict(PATH=os.environ["PATH"], HOME=str(home), TERM="xterm-256color", COLORTERM="truecolor")
    hosts = [plain, dict(plain, NO_COLOR="1", TERM="dumb"), dict(plain, TERM="xterm-kitty", TERM_PROGRAM="ghostty")]
    seen = []
    for profile in ["", "mono", "pixels"]:
        argv = [binary, "--snapshot", "80", "24", "", profile]
        taken = {subprocess.check_output(argv, env=env, text=True, timeout=5) for env in hosts}
        assert len(taken) == 1, profile
        seen.append(taken.pop())
    normal, mono, pixels = seen
    assert mono.startswith(normal) and len(mono.splitlines()) == 48 and set(mono[len(normal) :]) <= set("rRbdu.\n")
    assert "\U0010eeee" in pixels and "\U0010eeee" not in normal
    assert subprocess.run([binary, "--snapshot", "80", "24", "", "other"], check=False, timeout=5).returncode == 2


def trace_counts(binary, home):
    """Twice the input does not mean twice the work where only a screen of it shows. No times are compared."""

    def trace(work, size):
        return json.loads(subprocess.check_output([binary, "--trace", work, str(size)], text=True, timeout=20))

    for work in ["typing", "panning", "restore", "restore-preview", "restore-full", "idle"]:
        small, large = trace(work, 200), trace(work, 400)
        again = trace(work, 200)
        for key in small.keys() - {"warmup", "times"}:
            assert small[key] == again[key], (work, key)
        assert small["events"] == len(small["warmup"]) + len(small["times"]), work
        same = ["paints", "layouts", "parses", "recuts", "wakeups"]
        assert [small[key] for key in same] == [large[key] for key in same], (work, small, large)
        if work in ("typing", "panning"):
            assert small["events"] == 100 and small["layouts"] == 1, small
        if work == "panning":
            assert small["parses"] == 1 and 0 < small["recuts"] <= 26 * small["events"], small
        if work.startswith("restore"):
            lists = 1 if work == "restore-full" else 2
            preview = work != "restore"
            for result, pages in [(small, 2), (large, 4)]:
                assert result["requests"] == 3 + lists * pages, result
                assert result["first_text"] == (3 if preview else result["requests"]), result
                assert result["paints"] == result["layouts"] == 3 + preview, result
                assert result["prepared"] >= result["rows"] - 202, result
            assert large["rows"] == 2 * small["rows"] + 1, (small, large)
        if work == "idle":
            # Five looks a second, and nothing to paint once the lists have arrived.
            assert small["wakeups"] <= 300 and small["paints"] <= 2, small

    # A reply that grows a few words at a time. Every piece is painted, and
    # only the block it lands in is read and laid out again, however long the
    # reply has become.
    small, large, again = trace("streaming", 200), trace("streaming", 400), trace("streaming", 200)
    for key in small.keys() - {"warmup", "times"}:
        assert small[key] == again[key], ("streaming", key)
    for result in (small, large):
        assert result["resumes"] == result["events"] == result["paints"] - 1 == result["layouts"] - 1, result
        assert result["resumed_bytes"] <= 400 * result["resumes"], result
        assert result["resumed_rows"] <= 16 * result["resumes"], result
    assert large["events"] > 1.9 * small["events"] and large["rows"] > small["rows"] + 150, (small, large)
    assert large["resumed_bytes"] * small["resumes"] <= 1.2 * small["resumed_bytes"] * large["resumes"], (small, large)


cases = [
    (finder_scope, "an empty Git list is the answer, and other folders are walked"),
    (incremental_build, "a changed compiler, library or word list is never left out of a build"),
    (pinned_compiler, "one definition pins the compiler, and its version is compared exactly"),
    (lint_status, "a linter that exits with an error fails the check"),
    (audit_checks, "the command audit reads the program and works without assertions"),
    (snapshot_profiles, "a snapshot does not depend on the terminal it is taken in"),
    (trace_counts, "typing, panning, restoring, streaming and waiting do a known amount of work"),
]


if __name__ == "__main__":
    failed = False
    for run, name in cases:
        if sys.argv[2:] and run.__name__ not in sys.argv[2:]:
            continue
        with tempfile.TemporaryDirectory() as folder:
            try:
                run(str(Path(sys.argv[1]).resolve()), Path(folder).resolve())
                print(f"PASS  {name}")
            except BaseException:  # noqa: BLE001 - every failure is printed
                failed = True
                print(f"FAIL  {name}")
                traceback.print_exc()
    sys.exit(failed)

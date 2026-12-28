#!/usr/bin/env python3
"""Forel keeps what it saves where XDG puts it, and makes no folder before it has something to save."""

import json
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

from host import Terminal
from parity import TALK, Codex, leave

XDG = ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME")


def tree(folder):
    """Without what macOS and its Python keep for programs that Forel starts."""
    found = sorted(str(p.relative_to(folder)) for p in folder.rglob("*"))
    return [name for name in found if name.split("/")[0] != "Library"]


def plain(codex, user, **more):
    """No settings file is named, and the home folder is one that nothing else writes to."""
    env = {k: v for k, v in codex.env.items() if k != "FOREL_CONFIG" and k not in XDG}
    return dict(env, HOME=str(user), PYTHONDONTWRITEBYTECODE="1", **more)


def quiet_cache(folder):
    """Word lists count as fresh, so nothing asks GitHub for them."""
    words = folder / "forel" / "words"
    words.mkdir(parents=True)
    (words / "state.json").write_text(json.dumps(dict(next=int(time.time()) + 86400)))
    return sorted(p.name for p in words.iterdir())


def plan_mode(t):
    t.see("Reply to Third")
    t.idle()
    t.send("\x1b[Z")
    t.see("Plan")
    t.idle()
    time.sleep(0.5)
    t.drain()
    leave(t)
    t.process.wait(timeout=5)


def nothing_for_a_look(binary, home):
    """A picture of the screen, the help and a conversation that is only read leave the home folder empty."""
    user, cache = home / "user", home / "cache"
    user.mkdir()
    codex = Codex(home, threads=dict(main=dict(turns=TALK)))
    env = plain(codex, user)
    for args in (["--snapshot", "108", "26"], ["--help"]):
        done = subprocess.run([binary, *args], check=False, env=env, capture_output=True, timeout=20)
        assert done.returncode == 0 and done.stdout, (args, done)
        assert tree(user) == [], (args, tree(user))
    kept = quiet_cache(cache)
    with Terminal([binary, "resume", "main"], dict(env, XDG_CACHE_HOME=str(cache)), columns=120, rows=34) as t:
        t.see("Reply to Third")
        t.idle()
        time.sleep(0.5)
        t.drain()
        leave(t)
        t.process.wait(timeout=5)
    assert tree(user) == [], tree(user)
    assert sorted(p.name for p in (cache / "forel" / "words").iterdir()) == kept


def usual_places(binary, home):
    """The first save makes the folders, for the user alone, and leaves no lock behind."""
    user, cache = home / "user", home / "cache"
    user.mkdir()
    codex = Codex(home, threads=dict(main=dict(turns=TALK)))
    kept = quiet_cache(cache)
    with Terminal([binary, "resume", "main"], plain(codex, user, XDG_CACHE_HOME=str(cache)), columns=120, rows=34) as t:
        plan_mode(t)
    found = tree(user)
    plans = ".local/state/forel/plans"
    assert f"{plans}/main" in found, found
    assert json.loads((user / plans / "main").read_text())["planning"]
    allowed = {".local", ".local/state", ".local/state/forel", plans, f"{plans}/main"}
    allowed |= {".config", ".config/forel", ".config/forel/config.json"}
    assert set(found) <= allowed, found
    for name in found:
        path = user / name
        assert not path.is_dir() or path.stat().st_mode & 0o777 == 0o700, (name, oct(path.stat().st_mode))
        assert not name.endswith(".lock"), found
    assert sorted(p.name for p in (cache / "forel" / "words").iterdir()) == kept


def named_folders(binary, home):
    """Each XDG folder is used when it is an absolute path, and ignored when it is not."""
    user, cache = home / "user", home / "cache"
    user.mkdir()
    codex = Codex(home, threads=dict(main=dict(turns=TALK)))
    quiet_cache(cache)
    env = plain(codex, user, XDG_CACHE_HOME=str(cache), XDG_STATE_HOME=str(home / "state"), XDG_CONFIG_HOME="settings")
    with Terminal([binary, "resume", "main"], env, columns=120, rows=34) as t:
        plan_mode(t)
    assert json.loads((home / "state" / "forel" / "plans" / "main").read_text())["planning"]
    assert not (user / ".local").exists() and not Path("settings").exists(), tree(user)
    assert set(tree(user)) <= {".config", ".config/forel", ".config/forel/config.json"}, tree(user)


cases = [
    (nothing_for_a_look, "looking leaves nothing in the home folder"),
    (usual_places, "the first save makes private folders where XDG puts them"),
    (named_folders, "XDG folders are used when they are absolute paths"),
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

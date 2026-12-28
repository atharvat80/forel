#!/usr/bin/env python3
"""Actions that must mean the same as in stock Codex, against a scripted peer."""

import base64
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
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def message(turn, text):
    return dict(
        id=turn,
        status="completed",
        items=[
            dict(type="userMessage", id="u" + turn, content=[dict(type="text", text=text)]),
            dict(type="agentMessage", id="a" + turn, text="Reply to " + text),
        ],
    )


def peer():
    """Answers from `rules`, a file the test can change, and logs every request."""
    lock = threading.Lock()
    home = Path(os.environ["PEER"])

    def send(**fields):
        # A test names the size of a large item instead of writing it out.
        text = re.sub(
            r'"pad":(\d+)', lambda m: '"pad":"' + "x" * int(m[1]) + '"', json.dumps(fields, separators=(",", ":"))
        )
        with lock:
            print(text, flush=True)

    def follow():
        seen = 0
        while True:
            lines = (home / "say").read_text().splitlines(True) if (home / "say").exists() else []
            while seen < len(lines) and lines[seen].endswith("\n"):
                send(**json.loads(lines[seen]))
                seen += 1
            time.sleep(0.01)

    threading.Thread(target=follow, daemon=True).start()
    started = 0
    for line in sys.stdin:
        with open(home / "calls", "a") as f:
            f.write(line)
        request = json.loads(line)
        if "id" not in request or "method" not in request:
            continue
        method, params, rid = request["method"], request.get("params") or {}, request["id"]
        rules = json.loads((home / "rules").read_text())
        results = rules.get("results", {})
        rows = {x["id"]: x for x in results.get("thread/list", {}).get("data", [])}
        if method in rules.get("silent", []):
            continue
        if method in rules.get("errors", {}):
            send(id=rid, error=rules["errors"][method])
            continue
        if method in ("thread/start", "thread/resume", "thread/fork"):
            name = params.get("threadId")
            folders = rules.get("cwd", {})
            folder = folders.get(name, os.getcwd())
            if method != "thread/resume":
                started += 1
                name = f"new{started}"
            thread = dict(dict(id=name, turns=[]), **rules.get("threads", {}).get(name, {}))
            if params.get("excludeTurns"):
                thread["turns"] = []
            send(
                id=rid,
                result=dict(
                    thread=thread,
                    cwd=params.get("cwd") or folders.get(name, folder),
                    model="fixture",
                    modelProvider="provider",
                    **rules.get("reply", {}).get(name, {}),
                ),
            )
            if "usage" in rules:
                send(
                    method="thread/tokenUsage/updated",
                    params=dict(threadId=name, turnId="three", tokenUsage=rules["usage"]),
                )
        elif method == "thread/turns/list":
            turns = [dict(x, items=[]) for x in rules["threads"][params["threadId"]]["turns"]]
            send(id=rid, result=dict(data=turns if params["sortDirection"] == "asc" else turns[-1:]))
        elif method == "thread/read":
            name = params["threadId"]
            thread = dict(rows.get(name, {}), **rules.get("threads", {}).get(name, {}))
            folder = rules.get("cwd", {}).get(name, thread.get("cwd") or os.getcwd())
            now = dict(thread, id=name, turns=[], cwd=folder)
            send(id=rid, result=dict(thread=dict(now, **rules.get("read", {}).get(name, {}))))
        elif method == "thread/list" and rows:
            # Without a list of providers Codex takes its own, and an empty list stands for all.
            wanted = params.get("modelProviders", ["provider"])
            found = [x for x in rows.values() if not wanted or x.get("modelProvider", wanted[0]) in wanted]
            send(id=rid, result=dict(results[method], data=found))
        elif method == "config/read" and params.get("cwd"):
            # Folders are trusted, unless a test names some. Then the one the app runs in still is.
            config = dict(dict(model_provider="provider"), **results.get(method, {}).get("config", {}))
            known = os.getcwd() if "projects" in config else params["cwd"]
            known = {} if rules.get("undecided") else {known: dict(trust_level="trusted")}
            config["projects"] = dict(known, **config.get("projects", {}))
            send(id=rid, result=dict(config=config))
        elif method == "thread/items/list":
            found = [
                dict(turnId=turn["id"], item=x)
                for turn in rules["threads"][params["threadId"]]["turns"]
                for x in turn["items"]
            ]
            at = int(params.get("cursor") or 0)
            end = at + params["limit"]
            send(id=rid, result=dict(data=found[at:end], nextCursor=str(end) if end < len(found) else None))
        elif method == "turn/start":
            send(id=rid, result=dict(turn=dict(id="live")))
        else:
            send(id=rid, result=results.get(method, dict(data=[])))


def stay_there(home):
    """Every session opens in its own folder, without a question about that."""
    (home / "prefs").write_text(json.dumps(dict(version=3, values=["resumeFolder=Session"])))


class Codex:
    def __init__(self, home, **rules):
        self.home = home
        shutil.copyfile(__file__, home / "codex")
        (home / "codex").chmod(0o700)
        self.rules(**rules)
        (home / "calls").touch()
        self.env = dict(
            os.environ,
            PATH=f"{home}:{os.environ['PATH']}",
            HOME=str(home),
            CODEX_HOME=str(home),
            PEER=str(home),
            FOREL_CONFIG=str(home / "prefs"),
        )

    def rules(self, **rules):
        # Replaced in one step, because the peer reads it at any time.
        (self.home / "next").write_text(json.dumps(rules))
        (self.home / "next").rename(self.home / "rules")

    def calls(self, method):
        lines = (self.home / "calls").read_text().splitlines(True)
        found = [json.loads(x) for x in lines if x.endswith("\n")]
        return [x.get("params") for x in found if x.get("method") == method]

    def say(self, method, **params):
        with open(self.home / "say", "a") as f:
            f.write(json.dumps(dict(method=method, params=params)) + "\n")


DOWN = "\x1b[B"
TALK = [message("one", "First"), message("two", "Second"), message("three", "Third")]


def rewind(t):
    t.send("/rewind\r")
    t.see("Edit an earlier message")
    t.send(DOWN + "\r")
    t.see("Rewind conversation?")
    t.send(DOWN + "\r")


def stale_rewind(binary, home):
    from host import Terminal

    codex = Codex(home, threads=dict(main=dict(turns=TALK)))
    with Terminal([binary, "resume", "main"], codex.env, columns=100, rows=34) as t:
        t.see("Reply to Third")
        t.idle()
        # Another window added a turn that is not on this screen.
        codex.rules(threads=dict(main=dict(turns=TALK + [message("four", "Fourth")])))
        rewind(t)
        t.see("Reply to Fourth")
        t.see("changed in another window")
        assert not codex.calls("thread/revert")
        t.send("\x11")


def unclear_rewind(binary, home):
    from host import Terminal

    codex = Codex(home, threads=dict(main=dict(turns=TALK)))
    failed = {"thread/revert": dict(code=-32603, message="could not reload")}
    with Terminal([binary, "resume", "main"], codex.env, columns=100, rows=34) as t:
        t.see("Reply to Third")
        t.idle()
        # Codex drops the turns and then fails, with history slow to arrive.
        codex.rules(threads=dict(main=dict(turns=TALK)), errors=failed, silent=["thread/resume"])
        rewind(t)
        t.until(lambda s: len(codex.calls("thread/resume")) == 2)
        t.see("Reading the conversation again")
        t.send("too early\r")
        t.see("Sends when Codex is ready")
        assert not codex.calls("turn/start")
        assert codex.calls("thread/revert") == [dict(threadId="main", beforeTurnId="two")]
        t.send("\x11")
        t.until(lambda s: "Quit" in s or t.process.poll() is not None)
        if t.process.poll() is None:
            t.send(DOWN + "\r")


def failed_rewind(binary, home):
    from host import Terminal

    codex = Codex(home, threads=dict(main=dict(turns=TALK)))
    failed = {"thread/revert": dict(code=-32603, message="could not reload")}
    with Terminal([binary, "resume", "main"], codex.env, columns=100, rows=34) as t:
        t.see("Reply to Third")
        t.idle()
        codex.rules(threads=dict(main=dict(turns=TALK)), errors=failed)
        rewind(t)
        t.see("Nothing was removed")
        t.idle()
        # This time the conversation cannot be read again either.
        codex.rules(
            threads=dict(main=dict(turns=TALK)),
            errors=dict(failed, **{"thread/resume": dict(code=-32603, message="gone")}),
        )
        rewind(t)
        t.see("forel resume main")
        t.see("› Second")
        t.send("\x15\x11")


def outside_revert(binary, home):
    from host import Terminal

    codex = Codex(home, threads=dict(main=dict(turns=TALK)))
    with Terminal([binary, "resume", "main"], codex.env, columns=100, rows=34) as t:
        t.see("Reply to Third")
        t.idle()
        codex.rules(threads=dict(main=dict(turns=TALK[:1])))
        codex.say("thread/reverted", threadId="main")
        t.see("removed in another window", absent="Reply to Third")
        t.send("\x11")


def pasted_keys(binary, home):
    from host import Terminal

    codex = Codex(home, threads=dict(main=dict(turns=TALK)))
    with Terminal([binary, "resume", "main"], codex.env, columns=100, rows=34) as t:
        t.see("Reply to Third")
        t.idle()
        # A terminal without bracketed paste. Each Enter used to send a line.
        t.send("first line\rsecond line\r")
        t.see("second line")
        t.idle()
        assert not codex.calls("turn/start")
        time.sleep(0.2)
        t.send("\x03")
        t.see("Draft cleared")
        t.send(f"!touch {home}/ran\r")
        t.see("Pasted as text")
        time.sleep(0.3)
        assert not codex.calls("thread/shellCommand") and not codex.calls("turn/start")
        t.send("\x03")
        t.see("Draft cleared", absent="!touch")
        # One line typed ahead of the screen still sends.
        t.send("hello there\r")
        t.until(lambda s: codex.calls("turn/start"))
        assert codex.calls("turn/start")[0]["input"][0]["text"] == "hello there"
        codex.say("turn/completed", threadId="main", turn=dict(id="live", status="completed"))
        t.idle()
        t.send("\x11")


def bare_fork(binary, home):
    from host import Terminal

    stay_there(home)
    saved = {
        "thread/list": dict(
            data=[dict(id="saved", name="Old work", cwd="/tmp"), dict(id="later", name="Newer", cwd="/tmp")]
        )
    }
    codex = Codex(home, results=saved)
    with Terminal([binary, "fork"], codex.env, columns=100, rows=34) as t:
        t.see("Fork a session")
        t.see("Old work")
        t.send("\r")
        t.until(lambda s: codex.calls("thread/fork"))
        assert codex.calls("thread/fork") == [dict(threadId="saved")]
        assert not codex.calls("thread/resume")
        t.idle()
        # The same list still resumes when that is what was asked for.
        t.send("/resume\r")
        t.see("Old work", absent="Fork a session")
        t.send("\r")
        t.until(lambda s: codex.calls("thread/resume"))
        assert codex.calls("thread/resume") == [dict(threadId="saved")] and len(codex.calls("thread/fork")) == 1
        t.send("\x11")


def other_folder(binary, home):
    from host import Terminal

    stay_there(home)
    far = home / "elsewhere"
    far.mkdir()
    codex = Codex(
        home,
        threads=dict(main=dict(turns=TALK)),
        cwd=dict(main=str(far)),
        results={"config/read": dict(config=dict(projects={str(far): dict(trust_level="trusted")}))},
    )
    with Terminal([binary], codex.env, columns=100, rows=34) as t:
        t.idle()
        # The first thread is blank and belongs to the folder Forel started in.
        t.send("/resume main\r")
        t.see("Reply to Third")
        t.idle()
        t.send("/new\r")
        t.until(lambda s: len(codex.calls("thread/start")) == 2)
        assert codex.calls("thread/start")[1]["cwd"] == str(far)
        assert not codex.calls("config/value/write")
        t.see("elsewhere", absent="Reply to Third")
        t.send("\x11")


TRUST = "Trust this folder?"


def trust_question(binary, home):
    """Codex saves a folder as trusted when a thread starts there, so ask first."""
    from host import Terminal

    stay_there(home)
    far = home / "far" / "deep"
    far.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(far.parent)], check=True)
    codex = Codex(
        home,
        threads=dict(main=dict(turns=TALK)),
        cwd=dict(main=str(far), new1="/tmp/start", new2="/tmp/start"),
        results={"config/read": dict(config=dict(projects={}))},
    )
    with Terminal([binary], codex.env, columns=100, rows=34) as t:
        t.idle()
        t.send("/permissions :workspace\r")
        # No thread starts before Codex has answered to that.
        t.see("Unavailable permission profile")
        # Nothing is asked about the folder Forel was started in.
        t.send("/provider provider other\r")
        t.until(lambda s: len(codex.calls("thread/start")) == 2)
        assert "cwd" not in codex.calls("thread/start")[1], codex.calls("thread/start")
        t.idle()
        # A saved session is not opened there without a word either.
        t.send("/resume main\r")
        t.see(TRUST)
        t.see("Do not open it")
        t.send("\r")
        t.see("The folder was not opened", absent=TRUST)
        t.idle()
        assert not codex.calls("thread/resume") and not codex.calls("config/value/write")
        t.send("/resume main\r")
        t.see(TRUST)
        t.send(DOWN + "\r")
        t.see("Reply to Third")
        t.idle()
        # The peer forgets it again, so the next questions are the same as the first.
        assert len(codex.calls("config/value/write")) == 1
        for answer in ("\r", "\x1b"):
            t.send("/new\r")
            t.see(TRUST)
            t.see("This covers the whole repository")
            if os.environ.get("SHOW"):
                print(t.screen())
            t.send(answer)
            t.see("Reply to Third", absent=TRUST)
            t.idle()
            assert len(codex.calls("thread/start")) == 2 and len(codex.calls("config/value/write")) == 1
        t.send("/new\r")
        t.see(TRUST)
        t.send(DOWN + "\r")
        t.until(lambda s: len(codex.calls("thread/start")) == 3)
        saved = codex.calls("config/value/write")[1:]
        assert [(x["keyPath"], x["value"]) for x in saved] == [(f'projects."{far.parent}".trust_level', "trusted")], (
            saved
        )
        assert codex.calls("thread/start")[2]["cwd"] == str(far)
        leave(t)


def copied(folder):
    """The request that takes the conversation, its model and its goal to another folder."""
    return dict(cwd=str(folder), threadId="main", modelProvider="provider", model="fixture", deferGoalContinuation=True)


def change_folder(binary, home):
    from host import Terminal

    stay_there(home)
    near, far = home / "near", home / "far away"
    near.mkdir(), far.mkdir()
    (home / "file").touch()
    guard = dict(approvalPolicy="on-request", approvalsReviewer="user")
    rules = dict(
        threads=dict(main=dict(turns=TALK), new2=dict(turns=TALK)),
        cwd=dict(main=str(near)),
        reply=dict(
            main=dict(guard, activePermissionProfile=dict(id=":read-only")),
            new1=dict(guard, activePermissionProfile=dict(id=":danger-full-access")),
            new2=dict(guard, activePermissionProfile=dict(id=":read-only")),
        ),
    )
    trusted = {str(x): dict(trust_level="trusted") for x in (near, far, home)}
    codex = Codex(
        home,
        results={
            "config/read": dict(config=dict(projects=trusted)),
            "thread/backgroundTerminals/list": dict(data=[dict(processId="1")]),
        },
        **rules,
    )
    with Terminal([binary, "resume", "main"], codex.env, columns=120, rows=34) as t:
        t.see("Reply to Third")
        t.idle()
        for folder, why in (
            ("nowhere", "There is no folder"),
            (str(home / "file"), "There is no folder"),
            (str(far), "/stop first"),
        ):
            t.send(f"/cd {folder}\r")
            t.see(why)
            t.idle()
        assert not codex.calls("thread/fork")
        codex.rules(results={"config/read": dict(config=dict(projects=trusted))}, **rules)
        # A copy that could do more than the original is not used.
        t.send("/cd ../far away\r")
        t.see("Stayed in this folder. Codex could change: Everything")
        t.see("Reply to Third", absent=" open")
        t.until(lambda s: codex.calls("thread/archive"))
        assert codex.calls("thread/unsubscribe") == codex.calls("thread/archive") == [dict(threadId="new1")]
        t.idle()
        t.send("/cd ../far away\r")
        t.until(lambda s: len(codex.calls("thread/unsubscribe")) == 2)
        t.see("Working in far away now")
        if os.environ.get("SHOW"):
            print(t.screen())
        assert codex.calls("thread/fork") == [copied(far)] * 2, codex.calls("thread/fork")
        assert codex.calls("thread/unsubscribe")[1:] == [dict(threadId="main")]
        t.see("Reply to Third", absent=" open")
        t.idle()
        # What it may do is the user's choice, whatever the new folder says.
        t.send("hello\r")
        t.until(lambda s: codex.calls("turn/start"))
        assert codex.calls("turn/start")[0].get("permissions", ":read-only") == ":read-only", codex.calls("turn/start")
        t.see("Working")
        t.send("/cd\r")
        t.see("Wait for the current turn")
        leave(t)
    # Without messages there is nothing to copy. A plain /cd goes home.
    codex.rules(results={"config/read": dict(config=dict(projects=trusted))})
    with Terminal([binary], codex.env, columns=120, rows=34) as t:
        t.idle()
        t.send("/cd\r")
        t.until(lambda s: len(codex.calls("thread/start")) == 2)
        assert codex.calls("thread/start")[1] == dict(cwd=str(home)) and len(codex.calls("thread/fork")) == 2
        leave(t)


def delete_for_good(binary, home):
    from host import Terminal

    threads = dict(main=dict(name="Old plans", turns=TALK))
    refused = {"thread/delete": dict(code=-32600, message="side chats are attached")}
    codex = Codex(home, threads=threads, errors=refused, results={"thread/list": dict(data=[dict(id="side")])})
    notes, other = home / "prefs.plan-main", home / "prefs.plan-other"
    notes.write_text("{}"), other.write_text("{}")
    with Terminal([binary, "resume", "main"], codex.env, columns=100, rows=34) as t:
        t.see("Reply to Third")
        t.idle()
        for answer in ("\r", "\x1b"):
            t.send("/delete\r")
            t.see("Delete this conversation?")
            t.see("Old plans")
            if os.environ.get("SHOW"):
                print(t.screen())
            t.send(answer)
            t.idle(absent="Delete this conversation?")
        assert not codex.calls("thread/delete")
        t.send("/delete\r")
        t.see("Delete this conversation?")
        t.send(DOWN + "\r")
        t.see("Not deleted. side chats are attached")
        t.see("Reply to Third")
        assert notes.exists()
        codex.rules(threads=threads, results={"thread/list": dict(data=[dict(id="side")])})
        t.idle()
        t.send("/delete\r")
        t.see("Delete this conversation?")
        t.send(DOWN + "\r")
        t.see("Conversation deleted", absent="Reply to Third")
        # The list is asked for twice, because an archived side chat counts too.
        assert codex.calls("thread/delete")[1] == dict(threadId="main", savedSideChatIds=["side"])
        assert [x["archived"] for x in codex.calls("thread/list") if x.get("attachedToThreadId") == "main"] == [
            False,
            True,
        ] * 2
        t.until(lambda s: not notes.exists())
        assert other.exists()
        t.idle()
        t.send("/delete\r")
        t.see("Nothing to delete yet")
        leave(t)


def git(folder, *args):
    who = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    return subprocess.run(["git", *who, *args], cwd=folder, check=True, capture_output=True, text=True).stdout


def worktrees(binary, home):
    """The same places and records as stock Codex, and none of the repository's programs run."""
    from host import Terminal

    stay_there(home)
    repo, ran = home / "app", home / "ran"
    work = repo / "sub folder"
    work.mkdir(parents=True)
    git(repo, "init", "-q")
    (repo / ".gitattributes").write_text("*.txt filter=own\n")
    (repo / ".gitignore").write_text("*.log\n")
    (work / "a.txt").write_text("one\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "first")
    (work / "a.txt").write_text("changed, not committed\n")
    git(repo, "config", "filter.own.smudge", f"touch '{ran}'; cat")
    git(repo, "config", "filter.own.clean", "cat")
    git(repo, "config", "filter.own.required", "true")
    hook = repo / ".git/hooks/post-checkout"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(f"#!/bin/sh\ntouch '{ran}'\n")
    hook.chmod(0o755)
    trusted = {"config/read": dict(config=dict(projects={str(repo): dict(trust_level="trusted")}))}
    rules = dict(
        threads={"main": dict(turns=TALK), "new1": dict(turns=TALK), FAR: dict(name="Old plans", updatedAt=1)},
        cwd=dict(main=str(work)),
    )
    codex = Codex(home, results=trusted, **rules)
    pool = home / "worktrees"

    def made():
        return sorted(pool.glob("*/app")) if pool.exists() else []

    def menu(t, downs, title="Worktrees"):
        t.idle()
        t.send("/worktree\r")
        t.see(title)
        t.send(DOWN * downs + "\r")

    with Terminal([binary, "resume", "main"], codex.env, columns=120, rows=34) as t:
        t.see("Reply to Third")
        menu(t, 0)
        t.until(lambda s: codex.calls("thread/unsubscribe"))
        (tree,) = made()
        there = tree / "sub folder"
        assert re.fullmatch("[0-9a-f]{4}", tree.parent.name) and (pool / ".metadata_never_index").exists() == (
            sys.platform == "darwin"
        )
        assert codex.calls("thread/fork") == [copied(there)], codex.calls("thread/fork")
        assert (there / "a.txt").read_text() == "one\n" and not ran.exists()
        assert git(tree, "status", "--porcelain") == "" and git(tree, "branch", "--show-current") == ""
        record = Path(git(tree, "rev-parse", "--absolute-git-dir").strip()) / "codex-thread.json"
        t.until(lambda s: record.exists())
        assert json.loads(record.read_text()) == dict(version=1, ownerThreadId="new1")
        # A new conversation leaves this one open.
        menu(t, 1)
        t.until(lambda s: codex.calls("thread/start"))
        t.see("What are we building?")
        (other,) = set(made()) - {tree}
        assert codex.calls("thread/start") == [dict(cwd=str(other / "sub folder"))], codex.calls("thread/start")
        assert len(codex.calls("thread/unsubscribe")) == 1
        t.until(lambda s: list(repo.glob(".git/worktrees/*/codex-thread.json"))[1:])
        # One from another program, with a conversation that can be resumed.
        third = pool / "00Ab" / "app"
        git(repo, "worktree", "add", "-q", "--detach", str(third))
        ran.unlink()
        Path(git(third, "rev-parse", "--absolute-git-dir").strip(), "codex-thread.json").write_text(
            json.dumps(dict(version=1, ownerThreadId=FAR))
        )
        git(repo, "worktree", "add", "-q", "--detach", str(home / "elsewhere"))
        ran.unlink()
        t.idle()

        def pick(name, downs):
            t.idle()
            t.send("/worktree\r")
            t.see("Worktrees    1 / 5")
            t.see("Old plans")
            t.send(name)
            t.see("/ 1")
            t.send("\r")
            t.see("Copy its path")
            if os.environ.get("SHOW"):
                print(t.screen())
            t.send(DOWN * downs + "\r")

        def delete(why):
            pick("Old plans", 2)
            t.see("Delete this worktree?")
            t.send(DOWN + "\r")
            t.see(why)
            t.idle()

        (third / "new.txt").write_text("mine")
        delete("contains modified or untracked files")
        (third / "new.txt").unlink()
        (third / "build.log").write_text("mine")
        delete("ignored files, such as build.log")
        assert (third / "build.log").read_text() == "mine"
        (third / "build.log").unlink()
        delete("Worktree deleted")
        assert not third.parent.exists() and tree.exists() and not ran.exists()
        assert not codex.calls("thread/delete")
        # The conversation moved on while Git was busy. The worktree is not lost.
        codex.rules(
            results={
                "config/read": dict(config={}),
                "thread/backgroundTerminals/list": dict(data=[dict(processId="1")]),
            },
            **rules,
        )
        t.send("/resume main\r")
        t.see("Reply to Third")
        menu(t, 0)
        t.see("/stop first")
        t.see("The new worktree is ready")
        assert len(made()) == 3
        leave(t)


def queue_waits(binary, home):
    from host import Terminal

    codex = Codex(home, threads=dict(main=dict(turns=TALK)), silent=["permissionProfile/list"])
    with Terminal([binary, "resume", "main"], codex.env, columns=100, rows=34) as t:
        t.see("Reply to Third")
        t.idle()
        t.send("start\r")
        t.until(lambda s: codex.calls("turn/start"))
        t.see("Working")
        t.send("after that\t")
        t.see("after that")
        # The turn ends while Codex still looks the profile up.
        t.send("/permissions :read-only\r")
        t.until(lambda s: codex.calls("permissionProfile/list"))
        codex.say("turn/completed", threadId="main", turn=dict(id="live", status="completed"))
        t.see("Ask Codex", absent="Working")
        time.sleep(0.3)
        t.drain()
        assert len(codex.calls("turn/start")) == 1
        t.send("\x11")
        t.until(lambda s: "Quit" in s or t.process.poll() is not None)
        if t.process.poll() is None:
            t.send(DOWN + "\r")


def replace_goal(binary, home):
    from host import Terminal

    goal = dict(objective="Reduce latency", status="paused")
    results = {
        "thread/goal/get": dict(goal=goal),
        "thread/goal/clear": dict(cleared=True),
        "thread/goal/set": dict(goal=dict(objective="Ship it", status="active")),
    }
    codex = Codex(home, threads=dict(main=dict(turns=TALK)), results=results)
    with Terminal([binary, "resume", "main"], codex.env, columns=100, rows=34) as t:
        t.see("Reply to Third")
        t.idle()
        t.send("/goal Ship it\r")
        t.see("Replace goal?")
        t.see("Now: Reduce latency")
        if os.environ.get("SHOW"):
            print(t.screen())
        t.send("\r")
        t.see("› /goal Ship it")
        assert not codex.calls("thread/goal/clear") and not codex.calls("thread/goal/set")
        t.send("\r")
        t.see("Now: Reduce latency")
        t.send(DOWN + "\r")
        t.see("Goal updated")
        assert len(codex.calls("thread/goal/clear")) == 1
        assert codex.calls("thread/goal/set") == [
            dict(threadId="main", origin="user", objective="Ship it", status="active")
        ]
        t.send("/goal PAUSE\r")
        t.until(lambda s: len(codex.calls("thread/goal/set")) == 2)
        assert codex.calls("thread/goal/set")[1] == dict(threadId="main", origin="user", status="paused")
        t.send("\x11")


def long_goal(binary, home):
    """A goal that Codex cannot take as text goes into a file before the old one is cleared."""
    from host import Terminal

    text = "Reduce latency " * 300 + "without new servers"
    results = {
        "initialize": dict(codexHome=str(home)),
        "thread/goal/get": dict(goal=dict(objective="Old", status="complete")),
        "thread/goal/clear": dict(cleared=True),
        "thread/goal/set": dict(goal=dict(objective="Kept in a file", status="active")),
        **{f"fs/{name}": {} for name in ("createDirectory", "writeFile", "remove")},
    }
    full = {"fs/writeFile": dict(code=-32603, message="disk full")}
    codex = Codex(home, threads=dict(main=dict(turns=TALK)), results=results, errors=full)
    with Terminal([binary, "resume", "main"], codex.env, columns=100, rows=34) as t:
        t.see("Reply to Third")
        t.idle()
        t.send("/goal \x1b[200~" + text + "\x1b[201~")
        t.send("\r")
        t.see("Its files could not be saved: disk full")
        t.see("without new servers")
        assert not codex.calls("thread/goal/clear") and not codex.calls("thread/goal/set")
        t.until(lambda s: codex.calls("fs/remove"))
        assert codex.calls("fs/remove")[0]["path"] == codex.calls("fs/createDirectory")[0]["path"]
        codex.rules(threads=dict(main=dict(turns=TALK)), results=results)
        t.send("\r")
        t.see("Goal updated")
        folder = codex.calls("fs/createDirectory")[1]["path"]
        saved = codex.calls("fs/writeFile")[1]
        assert re.fullmatch(re.escape(str(home)) + r"/attachments/[0-9a-f-]{36}", folder), folder
        assert saved["path"] == folder + "/goal-objective.md" and base64.b64decode(saved["dataBase64"]).decode() == text
        [goal] = codex.calls("thread/goal/set")
        assert goal["objective"] == f"Read the Codex goal objective file at {saved['path']} before continuing."
        order = [json.loads(x).get("method") for x in (home / "calls").read_text().splitlines()]
        assert order.index("thread/goal/clear") > len(order) - 1 - order[::-1].index("fs/writeFile")
        assert len(codex.calls("fs/remove")) == 1
        # Editing it brings back the text.
        kept = dict(results)
        kept["thread/goal/get"] = dict(goal=dict(objective=goal["objective"], status="active"))
        kept["fs/readFile"] = dict(dataBase64=saved["dataBase64"])
        codex.rules(threads=dict(main=dict(turns=TALK)), results=kept)
        t.send("/goal edit\r")
        t.see("without new servers")
        t.send("\x11")
        t.see("Quit workspace?")
        t.send(DOWN + "\r")


def outside_events(binary, home):
    from host import Terminal

    running = dict(id="live", status="inProgress", items=message("live", "Fourth")["items"][:1])
    codex = Codex(home, threads=dict(main=dict(turns=TALK + [running], status=dict(type="active", activeFlags=[]))))
    with Terminal([binary, "resume", "main"], codex.env, columns=120, rows=34) as t:
        t.see("Working")
        codex.say("thread/status/changed", threadId="main", status=dict(type="idle"))
        t.see("Ask Codex", absent="Working")
        codex.say("thread/name/updated", threadId="main", threadName="Renamed elsewhere")
        t.see("Renamed elsewhere")
        codex.rules(threads=dict(main=dict(turns=TALK)))
        codex.say("thread/closed", threadId="main")
        t.until(lambda s: len(codex.calls("thread/resume")) == 2)
        t.see("It is open again")
        t.send("\x11")
        t.until(lambda s: "Quit" in s or t.process.poll() is not None)
        if t.process.poll() is None:
            t.send(DOWN + "\r")


def typed_model(binary, home):
    from host import Terminal

    levels = [dict(reasoningEffort=x, description=x) for x in ("low", "high")]
    catalog = dict(
        data=[
            dict(
                model=x,
                defaultReasoningEffort="low",
                supportedReasoningEfforts=levels,
                serviceTiers=[dict(id="priority", name="Fast")],
            )
            for x in ("fixture", "other")
        ]
    )
    codex = Codex(home, threads=dict(main=dict(turns=TALK)), results={"model/list": catalog})
    with Terminal([binary, "resume", "main"], codex.env, columns=120, rows=34) as t:
        t.see("Reply to Third")
        t.idle()
        t.send("/model other --reasoning=huge\r")
        t.see("Available: low, high")
        t.send("/model other --reasoning=high --speed=fast\r")
        t.see("from your next message")
        t.send("go\r")
        t.until(lambda s: codex.calls("turn/start"))
        turn = codex.calls("turn/start")[0]
        assert (turn["model"], turn["collaborationMode"]["settings"]["reasoning_effort"], turn["serviceTier"]) == (
            "other",
            "high",
            "priority",
        ), turn
        codex.say("turn/completed", threadId="main", turn=dict(id="live", status="completed"))
        t.idle()
        t.send("\x11")


def start_flags(binary, home):
    """The first prompt, its images, the model and the folder, as `codex` takes them."""
    from host import Terminal

    work, png = home / "work", home / "a.png"
    work.mkdir()
    png.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(8))
    far = dict(id=FAR, name="Old plans", cwd="/far/away", updatedAt=1)
    codex = Codex(
        home, threads={FAR: dict(turns=TALK)}, cwd={FAR: "/far/away"}, results={"thread/list": dict(data=[far])}
    )
    sent = lambda i: codex.calls("turn/start")[i]

    def start(*args, cwd="."):
        return Terminal(
            ["/bin/sh", "-c", 'cd "$1" && shift && exec "$@"', "sh", str(cwd), binary, *args],
            codex.env,
            columns=110,
            rows=34,
        )

    def done(t, thread):
        codex.say("turn/completed", threadId=thread, turn=dict(id="live", status="completed"))
        leave(t)
        (home / "say").unlink()

    def said(turn):
        return [x.get("text") or x.get("path") for x in turn["input"]]

    # Nothing is run or opened after a mistake.
    for args, why in (
        (["--sandbox", "x"], "no option --sandbox"),
        (["archive", "x"], "codex archive"),
        (["fix", "it"], "in quotes"),
        (["-m"], "needs a value"),
        (["-C", "nowhere"], "Cannot open the folder nowhere"),
        (["-i", "nothing.png"], "nothing.png"),
    ):
        out = subprocess.run(
            [binary, *args],
            env=codex.env,
            capture_output=True,
            text=True,
            timeout=10,
            stdin=subprocess.DEVNULL,
            check=False,
        )
        assert out.returncode == 2 and why in out.stdout, (args, out)
    assert (
        "--model MODEL"
        in subprocess.run(
            [binary, "--help"], env=codex.env, capture_output=True, text=True, timeout=10, check=True
        ).stdout
    )
    assert not codex.calls("initialize")
    # A slash or an exclamation mark is only text here.
    with start("-m", "other", "-C", "work", "-i", "a.png", "--", "/new things\nfor $HOME", cwd=home) as t:
        t.until(lambda s: codex.calls("turn/start"))
        assert codex.calls("thread/start") == [dict(model="other")], codex.calls("thread/start")
        assert sent(0)["model"] == "other" and said(sent(0)) == ["/new things\nfor $HOME", str(png)], sent(0)
        t.see("/new things")
        done(t, "new1")
    # The folder is given, so nothing asks about it.
    with start(f"--cd={work}", "--model=other", "resume", FAR, "go on") as t:
        t.until(lambda s: len(codex.calls("turn/start")) == 2)
        assert codex.calls("thread/resume")[-1]["cwd"] == str(work), codex.calls("thread/resume")
        assert sent(1)["model"] == "other" and sent(1)["threadId"] == FAR and said(sent(1)) == ["go on"], sent(1)
        done(t, FAR)
    # After --last the text is the prompt. It waits until the folder is chosen.
    with start("resume", "--last", "once more") as t:
        t.see(FOLDERS)
        assert len(codex.calls("turn/start")) == 2
        t.send("\r")
        t.until(lambda s: len(codex.calls("turn/start")) == 3)
        assert said(sent(2)) == ["once more"] and sent(2)["threadId"] == FAR and sent(2)["model"] == "fixture"
        done(t, FAR)
    # Images alone are enough, and the model goes to the session that is picked.
    with start("-mother", "resume", "-C", str(work), "-i", str(png)) as t:
        t.see("Old plans")
        assert len(codex.calls("turn/start")) == 3
        t.send("\r")
        t.until(lambda s: len(codex.calls("turn/start")) == 4)
        assert said(sent(3))[-1] == str(png) and sent(3)["threadId"] == FAR and sent(3)["model"] == "other", sent(3)
        done(t, FAR)


def mcp_commands(binary, home):
    """`/mcp verbose` lists everything, and `/mcp login` signs in through the browser."""
    from host import Terminal

    # Stands in for the browser. Both names, because Linux has the second one.
    for name in ("open", "xdg-open"):
        (home / name).write_text(f'#!/bin/sh\necho "$@" >> "{home}/opened"\n')
        (home / name).chmod(0o755)
    page = "https://auth.example.invalid/start?state=1"
    docs = dict(
        name="team docs",
        authStatus="notLoggedIn",
        runtimeStatus="authenticationRequired",
        tools={},
        resources=[],
        resourceTemplates=[],
    )
    files = dict(
        name="files",
        authStatus="unsupported",
        runtimeStatus="connected",
        tools=dict(write={}, read={}),
        resources=[dict(name="root", title="Home", uri="file:///x")],
        resourceTemplates=[dict(name="any", uriTemplate="file:///{p}")],
    )
    answers = {
        "mcpServerStatus/list": dict(data=[docs, files]),
        "mcpServer/oauth/login": dict(authorizationUrl=page, loginId="L1"),
    }
    codex = Codex(home, threads=dict(main=dict(turns=TALK)), results=answers)

    def finished(login, **more):
        codex.say("mcpServer/oauthLogin/completed", name="team docs", threadId="main", loginId=login, **more)

    with Terminal([binary, "resume", "main"], codex.env, columns=120, rows=44) as t:
        t.see("Reply to Third")
        t.idle()
        t.send("/mcp verbose\r")
        s = t.see("Resource templates: any (file:///{p})")
        for part in (
            "team docs   needs sign-in",
            "Sign-in: Signed out",
            "files   connected",
            "Tools: read, write",
            "Resources: Home (file:///x)",
        ):
            assert part in s, (part, s)
        assert codex.calls("mcpServerStatus/list") == [dict(threadId="main", detail="full", limit=50, cursor=None)]
        t.send("/mcp nonsense\r")
        t.see("Usage   /mcp")
        t.send("\x03")
        t.idle()
        t.send("/mcp login team  docs --environment=box\r")
        t.see(page)
        t.until(lambda s: (home / "opened").exists())
        assert (home / "opened").read_text().split() == [page]
        assert codex.calls("mcpServer/oauth/login") == [dict(name="team docs", threadId="main", environmentId="box")]
        # The attempt before this one was cancelled. Only this one counts.
        finished("L0", success=False, error="cancelled")
        finished("L1", success=True)
        t.see("Signed in to team docs")
        assert "cancelled" not in t.screen()
        # Anything but a web page stays closed.
        answers["mcpServer/oauth/login"] = dict(authorizationUrl="file:///etc/passwd", loginId="L2")
        codex.rules(threads=dict(main=dict(turns=TALK)), results=answers)
        t.idle()
        t.send("/mcp login team docs\r")
        t.see("Could not open the link")
        finished("L2", success=False, error="The code expired")
        t.see("The code expired")
        codex.rules(
            threads=dict(main=dict(turns=TALK)),
            errors={"mcpServer/oauth/login": dict(code=-1, message="No such server")},
        )
        t.idle()
        t.send("/mcp login nobody\r")
        t.see("No such server")
        assert (home / "opened").read_text().split() == [page]
        t.send("\x11")


def plugin_changes(binary, home):
    """Install, switch and remove plugins. Nothing happens before the question is answered."""
    from host import Terminal

    def plugin(name, **more):
        return dict(
            dict(
                id=name + "@shop",
                name=name,
                installed=False,
                enabled=False,
                localVersion="1.2",
                source=dict(type="local", path="/shop/" + name),
                installPolicy="AVAILABLE",
                availability="AVAILABLE",
            ),
            **more,
        )

    far = plugin("cloudy", source=dict(type="remote"), remotePluginId="remote-7")
    shop = [plugin("greeter"), plugin("closed", availability="DISABLED_BY_ADMIN")]
    about = dict(
        description="Says hello.",
        summary=shop[0],
        hooks=[dict(key="k", eventName="sessionStart")],
        mcpServers=["hello-server"],
        skills=[dict(name="greeter:hello")],
        apps=[],
    )

    def rules(installed, available, **more):
        def market(rows):
            return dict(
                marketplaces=[dict(name="shop", path="/shop/market.json", plugins=rows)], marketplaceLoadErrors=[]
            )

        catalog = market(installed + available)
        catalog["marketplaces"].append(dict(name="online", path=None, plugins=[far]))
        codex.rules(
            threads=dict(main=dict(turns=TALK)),
            results={
                "plugin/installed": market(installed),
                "plugin/list": catalog,
                "plugin/read": dict(plugin=about),
                "plugin/uninstall": {},
                "plugin/install": dict(
                    authPolicy="ON_INSTALL",
                    appsNeedingAuth=[dict(id="a", name="Mailbox", installUrl="https://example.invalid/mail")],
                ),
                "config/value/write": dict(status="ok", version="v2"),
            },
            **more,
        )

    codex = Codex(home)
    rules([], shop)

    def act(t, name, keys, title="Change this plugin?"):
        t.idle()
        t.send("/plugins\r")
        t.see("cloudy")
        t.send(name)
        t.see("greeter" if name == "greeter" else name, absent="cloudy" if name != "cloudy" else "greeter")
        t.send("\r")
        s = t.see("MCP servers: hello-server")
        if title:
            t.send("\r")
            t.see(title)
            if os.environ.get("SHOW"):
                print(s, t.screen())
            t.send(keys)
        return s

    with Terminal([binary, "resume", "main"], codex.env, columns=120, rows=34) as t:
        t.see("Reply to Third")
        s = act(t, "greeter", "\r")
        assert "Hooks: sessionStart" in s and "Source: /shop/greeter" in s and "Available" in s, s
        # Back on the page of the plugin, then in the list, then out.
        t.see("↵ Install", absent="Change this plugin?")
        t.send("\x1b")
        t.see("Refresh")
        t.send("\x1b")
        t.idle(absent="Refresh")
        assert not codex.calls("plugin/install")
        act(t, "greeter", DOWN + "\r")
        t.see("greeter is installed")
        t.see("Mailbox   https://example.invalid/mail")
        assert codex.calls("plugin/install") == [dict(marketplacePath="/shop/market.json", pluginName="greeter")]
        act(t, "cloudy", DOWN + "\r")
        t.until(lambda s: len(codex.calls("plugin/install")) == 2)
        assert codex.calls("plugin/install")[1] == dict(remoteMarketplaceName="online", pluginName="remote-7")
        # The admin has the last word.
        s = act(t, "closed", "", title="")
        assert "Your workspace admin has disabled" in s and "Install" not in s.split("Your workspace")[1], s
        t.send("\r")
        t.idle()
        assert "Change this plugin?" not in t.screen()
        t.send("\x1b")
        t.see("Refresh")
        t.send("\x1b")
        t.see("Reply to Third", absent="Refresh")
        rules([dict(shop[0], installed=True, enabled=True)], shop[1:])
        act(t, "greeter", DOWN + "\r")
        t.see("greeter turned off")
        assert codex.calls("config/value/write") == [
            dict(keyPath='plugins."greeter@shop"', value=dict(enabled=False), mergeStrategy="upsert")
        ]
        act(t, "greeter", DOWN * 2 + "\r")
        t.see("greeter removed")
        assert codex.calls("plugin/uninstall") == [dict(pluginId="greeter@shop")]
        rules([], shop, errors={"plugin/install": dict(code=-1, message="The download failed")})
        act(t, "greeter", DOWN + "\r")
        t.see("The download failed")
        t.send("\x11")


def hook_trust(binary, home):
    """A hook is shown in full before it is trusted, and only that version of it is."""
    from host import Terminal

    long = "python3 check.py --first " + "x" * 150 + " --last"

    def hook(key, trust, **more):
        return dict(
            dict(
                key=key,
                eventName="preToolUse",
                handlerType="command",
                command="run " + key,
                currentHash="sha-" + key,
                trustStatus=trust,
                enabled=True,
                sourcePath="/etc/hooks.json",
                pluginId=None,
                matcher=None,
            ),
            **more,
        )

    hooks = [
        hook("a", "trusted"),
        hook("b", "untrusted", command=long, matcher="Bash", eventName="sessionStart"),
        hook("c", "modified"),
        hook("d", "managed"),
    ]

    def rules(hooks, **more):
        codex.rules(
            threads=dict(main=dict(turns=TALK)),
            results={
                "hooks/list": dict(data=[dict(cwd="/", hooks=hooks, warnings=[], errors=[])]),
                "config/batchWrite": dict(status="ok", version="v2"),
            },
            **more,
        )

    codex = Codex(home)
    rules(hooks)
    saved = lambda: [x["edits"][0]["value"] for x in codex.calls("config/batchWrite")]

    def pick(t, row, answer):
        t.see("Hooks    ")
        t.send(row + "\r")
        s = t.see("Change this hook?")
        if os.environ.get("SHOW"):
            print(s)
        t.send(answer)
        return s

    with Terminal([binary, "resume", "main"], codex.env, columns=120, rows=36) as t:
        t.see("Reply to Third")
        t.idle()
        t.send("/hooks\r")
        s = t.see("Hooks    1 / 5")
        for part in (
            "Review all 2 new hooks",
            "On   run a",
            "New, needs review",
            "Changed, needs review",
            "Managed   run d",
        ):
            assert part in s, (part, s)
        # Enter alone never trusts anything.
        s = pick(t, "SessionStart", "\r")
        assert "--last" in s and "SessionStart for Bash" in s and "From /etc/hooks.json" in s, s
        assert not saved()
        t.see("Hooks    1 / 1")
        t.send("\x15")
        t.see("Hooks    1 / 5")
        pick(t, "SessionStart", DOWN + "\r")
        t.until(lambda s: saved())
        assert saved() == [dict(b=dict(trusted_hash="sha-b"))], saved()
        edit = codex.calls("config/batchWrite")[0]
        assert (
            edit["reloadUserConfig"] is True
            and edit["edits"][0]["keyPath"] == "hooks.state"
            and edit["edits"][0]["mergeStrategy"] == "upsert"
        )
        s = pick(t, "Review all", DOWN + "\r")
        assert "run c" in s and "--last" in s and "run a" not in s, s
        t.until(lambda s: len(saved()) == 2)
        assert saved()[1] == dict(b=dict(trusted_hash="sha-b"), c=dict(trusted_hash="sha-c"))
        rules(hooks[:1] + hooks[3:])
        pick(t, "run a", DOWN + "\r")
        t.until(lambda s: len(saved()) == 3)
        assert saved()[2] == dict(a=dict(enabled=False))
        # The organization's hooks can only be read.
        s = pick(t, "Managed", DOWN + "\r")
        assert "always on" in s and "Turn off" not in s, s
        t.see("Hooks    1 / 1")
        t.send("\x15")
        rules(hooks[:1], errors={"config/batchWrite": dict(code=-1, message="The settings are read-only")})
        pick(t, "run a", DOWN + "\r")
        t.see("The settings are read-only")
        assert len(saved()) == 4
        t.idle()
        t.send("\x11")


def less_motion(binary, home):
    """Nothing moves when the system asks for less motion, whatever the setting says."""
    from host import Terminal

    codex = Codex(home, threads=dict(main=dict(turns=TALK)))
    (home / "prefs").write_text("version=1\npet=Off\n")
    for asked in (0, 1):
        (home / "say").unlink(missing_ok=True)
        # What macOS and a Linux desktop answer.
        for name, text in (("defaults", asked), ("gdbus", f"(<uint32 {asked}>,)")):
            (home / name).write_text(f"#!/bin/sh\necho '{text}'\n")
            (home / name).chmod(0o700)
        with Terminal([binary, "resume", "main"], codex.env, columns=100, rows=34) as t:
            t.see("Reply to Third")
            t.idle()
            t.send("/settings\r")
            t.see("Settings")
            t.send("effects")
            t.see("Off for now" if asked else "The spinner")
            t.send("\x1b")
            t.see("Reply to Third")
            # Also in a conversation that opens later.
            t.send("/new\r")
            t.until(lambda s: "Reply to Third" not in s)
            t.idle()
            codex.say("turn/started", threadId="new1", turn=dict(id="busy", status="inProgress", items=[]))
            t.see("Stop")
            seen, end = set(), time.time() + 1.2
            while time.time() < end:
                t.drain()
                seen |= set(t.screen()) & set("◐◓◑◒")
            assert (len(seen) == 1) if asked else (len(seen) > 2), (asked, seen)
            codex.say("turn/completed", threadId="new1", turn=dict(id="busy", status="completed", items=[]))
            t.idle()
            t.send("\x11")


def keymap(binary, home):
    """Keys changed in either program hold here, and no key is saved that stock Codex would refuse to start with."""
    from host import Terminal

    codex = Codex(home)

    def rules(**keys):
        layers = [dict(name=dict(type="user"), version="v7")]
        codex.rules(
            threads=dict(main=dict(turns=TALK)),
            results={
                "config/read": dict(config=dict(tui=dict(keymap=dict(keys, editor=dict(yank=None)))), layers=layers),
                "turn/start": dict(turn=dict(id="live", status="inProgress", items=[])),
                "turn/interrupt": {},
                "config/batchWrite": dict(status="ok", version="v8"),
            },
        )

    mine = dict(
        composer=dict(submit="f5", queue=["ctrl-x ctrl-s"]),
        chat=dict(interrupt_turn=["alt-i"]),
        **{"global": dict(find_transcript=["f3", "f6"])},
    )
    rules(**mine)
    saved = lambda: [
        (x["edits"][0]["keyPath"], x["edits"][0]["value"], x["expectedVersion"])
        for x in codex.calls("config/batchWrite")
    ]

    def change(t, name, *keys):
        t.send("/keymap\r")
        t.see("Change keys")
        t.send(name + "\r")
        s = t.see("Now   ")
        for key, answer in keys:
            t.send(key)
            s = t.see(answer)
            if os.environ.get("SHOW"):
                print(s)
        return s

    with Terminal([binary, "resume", "main"], codex.env, columns=110, rows=36) as t:
        t.see("Reply to Third")
        t.idle()
        t.until(lambda s: codex.calls("config/read"))
        t.idle()
        # Enter only adds a line now, and still picks from a list.
        t.send("one")
        t.see("› one")
        # Several lines in one read would be a paste.
        t.send("\r")
        t.until(lambda s: "F5 Send" in s and "↵ Send" not in s and not codex.calls("turn/start"))
        time.sleep(0.15)
        t.send("two")
        t.see("two")
        assert not codex.calls("turn/start")
        t.send("\x1b[15~")
        t.until(lambda s: codex.calls("turn/start"))
        assert codex.calls("turn/start")[0]["input"][0]["text"] == "one\ntwo"
        codex.say("turn/started", threadId="main", turn=dict(id="live", status="inProgress", items=[]))
        t.see("Alt-I Stop")
        t.send("\x1b")
        t.see("This key was changed")
        assert not codex.calls("turn/interrupt")
        t.send("\x1bi")
        t.until(lambda s: codex.calls("turn/interrupt"))
        codex.say("turn/completed", threadId="main", turn=dict(id="live", status="interrupted", items=[]))
        t.idle()
        t.send("\x1b[17~")
        t.see("Previous")
        t.send("\x1b")
        t.until(lambda s: "Previous" not in s)

        s = change(
            t,
            "Send",
        )
        assert "F5" in s and "Usually   Enter" in s and "Turn off" not in s, s
        t.send("\x1b")
        t.see("Change keys", absent="Usually")
        t.send("\x1b")
        t.idle(absent="Change keys")
        change(
            t,
            "Earlier",
            ("\r", "Use Ctrl or Alt"),
            ("\x14", "Ctrl-T already does something"),
            ("x", "X is needed for writing"),
            ("\x1b[15~", "F5 already belongs to “Send”"),
            ("\x13", "Ctrl-S already belongs to “Queue"),
            ("\t", "Tab is the usual key for “Queue"),
        )
        assert not saved()
        t.send("\x1b[21~")
        t.until(lambda s: saved())
        assert saved() == [("tui.keymap.composer.history_search_previous", ["f10"], "v7")], saved()
        t.idle()

        rules(composer=dict(submit="enter", history_search_previous="f10"), chat=dict(interrupt_turn=["ctrl-r"]))
        s = change(t, "Earlier", (DOWN * 3 + "\r", "Ctrl-R now belongs to “Stop Codex”"))
        assert len(saved()) == 1
        change(t, "Stop", (DOWN + "\r", "One more key"))
        t.send("\x1bj")
        t.until(lambda s: len(saved()) == 2)
        assert saved()[1][:2] == ("tui.keymap.chat.interrupt_turn", ["ctrl-r", "alt-j"]), saved()
        change(t, "Stop", (DOWN * 2, "Turn off"))
        t.send("\r")
        t.until(lambda s: len(saved()) == 3)
        assert saved()[2][:2] == ("tui.keymap.chat.interrupt_turn", []), saved()
        change(t, "Stop", (DOWN * 3, "Back to the usual key"))
        t.send("\r")
        t.until(lambda s: len(saved()) == 4)
        assert saved()[3][:2] == ("tui.keymap.chat.interrupt_turn", None), saved()
        t.idle()
        t.send("\x11")


def model_refresh(binary, home):
    """Open from cache while discovery is stalled, then use a model that arrived on retry."""
    from host import Terminal

    cached = dict(model="fixture", displayName="Original")
    hidden = dict(model="legacy", displayName="Retired", hidden=True)
    fresh = dict(
        model="team/new",
        displayName="New arrival",
        supportedReasoningEfforts=[dict(reasoningEffort=x) for x in ("low", "high")],
        defaultReasoningEffort="high",
        serviceTiers=[dict(id="quick", name="Fast")],
    )
    codex = Codex(home, threads=dict(main=dict(turns=TALK)), results={"model/list": dict(data=[cached, hidden])})
    with Terminal([binary, "resume", "main"], codex.env, columns=120, rows=34) as t:
        t.see("Reply to Third")
        t.until(lambda s: codex.calls("model/list"))
        t.idle()
        codex.rules(silent=["model/list"])
        t.send("/model\r")
        t.until(lambda s: len(codex.calls("model/list")) == 2)
        t.see("Original", absent="Retired")
        codex.rules(results={"model/list": dict(data=[cached, hidden, fresh])})
        t.send("\x12")
        t.see("New arrival", absent="Retired")
        assert codex.calls("model/list") == [dict(modelProvider="provider", includeHidden=True)] * 3
        t.send("team/new\r")
        t.see("high (default)")
        t.send("\t")
        t.see("team/new   high   for this session only")
        t.send("/fast on\r")
        t.see("Fast mode on")
        t.send("go\r")
        t.until(lambda s: codex.calls("turn/start"))
        turn = codex.calls("turn/start")[0]
        assert turn["model"] == "team/new" and turn["serviceTier"] == "quick", turn
        assert turn["collaborationMode"]["settings"]["reasoning_effort"] == "high"
        assert not codex.calls("config/batchWrite")
        codex.say("turn/completed", threadId="main", turn=dict(id="live", status="completed"))
        t.idle()
        t.send("\x11")


def default_model(binary, home):
    """A picked model becomes Codex's default, except where stock keeps it to the session."""
    from host import Terminal

    levels = [dict(reasoningEffort=x, description=f"{x} effort") for x in ("low", "high", "ultra")]
    catalog = dict(
        data=[
            dict(model=x, defaultReasoningEffort="low", supportedReasoningEfforts=levels) for x in ("fixture", "other")
        ]
    )
    answers = {
        "model/list": catalog,
        "config/read": dict(config=dict(model="fixture", model_reasoning_effort="high", model_provider="provider")),
        "config/batchWrite": dict(status="ok", version="v2"),
    }
    codex = Codex(home, threads=dict(main=dict(turns=TALK)), results=answers)

    def edits(n):
        t.until(lambda s: len(codex.calls("config/batchWrite")) >= n)
        saved = codex.calls("config/batchWrite")
        assert len(saved) == n and saved[-1]["reloadUserConfig"] is True, saved
        assert all(x["mergeStrategy"] == "replace" for x in saved[-1]["edits"])
        return {x["keyPath"]: x["value"] for x in saved[-1]["edits"]}

    def pick(name, level, key="\r"):
        t.idle()
        t.send("/model\r")
        t.see("Model    ")
        t.see("/ 2")
        t.send(name)
        t.see("/ 1")
        t.send("\r")
        t.see("Reasoning level")
        t.see("low (default)")
        if os.environ.get("SHOW"):
            print(t.screen())
        t.send(level)
        t.see("/ 1")
        t.send(key)

    with Terminal([binary, "resume", "main"], codex.env, columns=120, rows=34) as t:
        t.see("Reply to Third")
        # The same model in a conversation that has begun: only its level changes.
        pick("fixture", "high")
        t.see("for this session only")
        pick("other", "high", "\t")
        t.see("other   high   for this session only")
        assert not codex.calls("config/batchWrite")
        pick("fixture", "low")
        t.see("saved as default")
        assert edits(1) == dict(model="fixture", model_reasoning_effort="low")
        # Ultra is never the default. The level saved before stays.
        pick("other", "ultra")
        t.see("ultra here, high saved as default")
        assert edits(2) == dict(model="other", model_reasoning_effort="high")
        t.send("go\r")
        t.until(lambda s: codex.calls("turn/start"))
        turn = codex.calls("turn/start")[0]
        assert (turn["model"], turn["collaborationMode"]["settings"]["reasoning_effort"]) == ("other", "ultra"), turn
        codex.say("turn/completed", threadId="main", turn=dict(id="live", status="completed"))
        # The default belongs to another provider, which may not have this model.
        codex.rules(threads=dict(main=dict(turns=TALK)), results=dict(answers, **{"config/read": dict(config={})}))
        pick("fixture", "low")
        t.see("for this session only")
        assert len(codex.calls("config/batchWrite")) == 2
        # Saved, but a project or a flag still decides.
        codex.rules(
            threads=dict(main=dict(turns=TALK)),
            results=dict(answers, **{"config/batchWrite": dict(status="okOverridden", version="v3")}),
        )
        pick("other", "low")
        t.see("another Codex config layer takes precedence")
        t.idle()
        t.send("\x11")


def large(text):
    """Three of these are more than one message may hold."""
    turns = [message(x, f"{text} {x}") for x in ("one", "two", "three")]
    for turn in turns:
        turn["items"][1]["pad"] = 12_000_000
    return turns


def large_thread(binary, home):
    from host import Terminal

    codex = Codex(
        home,
        threads=dict(main=dict(turns=large("Large")), small=dict(turns=TALK), other=dict(turns=large("Second"))),
        usage=dict(total=dict(totalTokens=5000), last=dict(totalTokens=5000), modelContextWindow=20000),
    )
    with Terminal([binary, "resume", "main"], codex.env, columns=100, rows=34) as t:
        s = t.see("Reply to Large three", timeout=12)
        assert s.index("Reply to Large one") < s.index("Large two") < s.index("Reply to Large three"), s
        t.see("% context")
        t.idle()
        # Asked for in ever smaller pages, because one page was too large as well.
        assert [x["limit"] for x in codex.calls("thread/items/list")][:3] == [100, 10, 1]
        t.send("/resume small\r")
        t.see("Reply to Third")
        t.idle()
        t.send("/resume other\r")
        t.see("Reply to Second three", timeout=12)
        t.idle()
        # Codex can also refuse the pages. The conversation before it stays.
        codex.rules(
            threads=dict(broken=dict(turns=large("Broken"))),
            errors={"thread/items/list": dict(code=-1, message="No pages")},
        )
        t.send("/resume broken\r")
        t.see("No pages", timeout=12)
        t.see("Reply to Second three")
        t.idle()
        t.send("still here\r")
        t.until(lambda s: codex.calls("turn/start"))
        assert codex.calls("turn/start")[0]["threadId"] == "other"
        codex.say("turn/completed", threadId="other", turn=dict(id="live", status="completed"))
        t.idle()
        t.send("\x11")


def quick_opening(binary, home):
    from host import Terminal

    turns = [message("one", "Quick")]
    turns[0]["items"][1]["pad"] = 20_000_000
    codex = Codex(home, threads=dict(main=dict(turns=TALK), long=dict(turns=turns)))
    with Terminal([binary, "resume", "main"], codex.env, columns=100, rows=34) as t:
        t.see("Reply to Third")
        t.idle()
        start = time.monotonic()
        t.send("/resume long\r")
        t.see("Reply to Quick", timeout=12)
        # It took five seconds while the app slept between pieces of the reply.
        assert time.monotonic() - start < 2.5, time.monotonic() - start
        t.idle()
        t.send("\x11")


def calm_opening(binary, home):
    from host import Terminal

    sessions = dict(data=[dict(id="old", name="Earlier work", cwd="/p", updatedAt=int(time.time()))])
    rules = dict(
        threads=dict(main=dict(turns=TALK), old=dict(name="Earlier work", turns=TALK)),
        results={"thread/list": sessions},
    )
    codex = Codex(home, **rules)
    with Terminal([binary, "resume", "main"], codex.env, columns=140, rows=34) as t:
        t.see("Reply to Third")
        t.see("Earlier work")
        t.idle()
        codex.rules(**rules, silent=["thread/resume", "thread/list"])
        t.send("/resume old\r")
        s = t.see("Opening conversation")
        assert "What are we building" not in s and "Earlier work" in s, s
        t.send("\x11")
        t.until(lambda s: "Quit" in s or t.process.poll() is not None)
        if t.process.poll() is None:
            t.send(DOWN + "\r")


FAR = "01a14e18-3338-7042-9283-db218d68faa5"
FOLDERS = "Which folder should Codex work in?"


def leave(t):
    t.send("\x11")
    t.until(lambda s: "Quit" in s or t.process.poll() is not None)
    if t.process.poll() is None:
        t.send(DOWN + "\r")


def by_name(binary, home):
    """A name opens its session, wherever it is in the list."""
    from host import Terminal

    rows = [
        dict(id="a", name="Fix login", cwd=""),
        dict(id="b", name="Twice", cwd=""),
        dict(id="c", name="", preview="Twice", cwd=""),
    ]
    codex = Codex(home, threads={x: dict(turns=TALK) for x in "abc"}, results={"thread/list": dict(data=rows)})
    with Terminal([binary, "resume", "Fix login"], codex.env, columns=100, rows=34) as t:
        t.see("Reply to Third")
        t.idle()
        assert codex.calls("thread/resume") == [dict(threadId="a")], codex.calls("thread/resume")
        t.send("/resume Twice\r")
        t.see("Several sessions have this name")
        t.idle()
        t.send("/new\r")
        t.until(lambda s: codex.calls("thread/start") and "Reply to Third" not in s)
        t.idle()
        # Already open, so it is only shown.
        t.send("/resume Fix login\r")
        t.see("Reply to Third")
        t.idle()
        assert len(codex.calls("thread/resume")) == 1
        leave(t)
    errors = {"thread/read": dict(code=-32600, message="invalid thread id")}
    codex.rules(results={"thread/list": dict(data=rows)}, errors=errors)
    with Terminal([binary, "resume", "Nobody"], codex.env, columns=100, rows=34) as t:
        t.see("No session has the ID or name")
        t.send("\x11")


def latest(binary, home):
    from host import Terminal

    codex = Codex(
        home, threads={FAR: dict(turns=TALK)}, results={"thread/list": dict(data=[dict(id=FAR, cwd=os.getcwd())])}
    )
    with Terminal([binary, "resume", "--last"], codex.env, columns=100, rows=34) as t:
        t.see("Reply to Third")
        t.idle()
        t.send("\x11")
    # Only this folder counts, and the newest one.
    first = codex.calls("thread/list")[0]
    assert first["limit"] == 1 and first["cwd"] == os.getcwd(), first
    codex.rules(results={"thread/list": dict(data=[])})
    with Terminal([binary, "fork", "--last", "--all"], codex.env, columns=100, rows=34) as t:
        t.see("No earlier session here")
        t.until(lambda s: len(codex.calls("thread/start")) == 1)
        t.idle()
        t.send("\x11")
    assert not codex.calls("thread/fork") and any(
        x["limit"] == 1 and x["cwd"] is None for x in codex.calls("thread/list")
    )


def choose_folder(binary, home):
    from host import Terminal

    here = os.getcwd()
    codex = Codex(home, threads={FAR: dict(turns=TALK)}, cwd={FAR: "/far/away"})

    def start(keys, method="resume"):
        with Terminal([binary, method, FAR], codex.env, columns=100, rows=34) as t:
            if keys:
                s = t.see(FOLDERS)
                assert "/far/away" in s and here[-12:] in s, s
                assert not codex.calls("thread/" + method)
                t.send(keys)
            t.see("Reply to Third")
            t.idle()
            t.send("\x11")
        found = codex.calls("thread/" + method)
        (home / "calls").write_text("")
        return found

    assert start("\r") == [dict(threadId=FAR)]
    # Leaving the question means the session's own folder.
    assert start("\x1b") == [dict(threadId=FAR)]
    # The answer to always use this one holds for the next time, too.
    assert start(DOWN * 3 + "\r") == [dict(threadId=FAR, cwd=here)]
    assert start("") == [dict(threadId=FAR, cwd=here)]


def review_targets(binary, home):
    from host import Terminal

    stay_there(home)
    repo = home / "repo"
    repo.mkdir()

    def git(*args):
        return subprocess.run(
            ["git", "-c", "user.name=T", "-c", "user.email=t@example.com", *args],
            cwd=repo,
            env=dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1"),
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    git("init", "-q", "--initial-branch=trunk")
    git("commit", "-q", "--allow-empty", "-m", "Lay the first stone")
    git("commit", "-q", "--allow-empty", "-m", 'Fix "quotes" | bars')
    for name in ("alpha", "main", "zeta"):
        git("branch", name)
    sha = git("rev-parse", "HEAD")
    codex = Codex(
        home,
        threads=dict(main=dict(turns=TALK)),
        cwd=dict(main=str(repo)),
        results={"review/start": dict(turn=dict(id="live"), reviewThreadId="main")},
    )

    def pick(*steps):
        with Terminal([binary, "resume", "main"], codex.env, columns=100, rows=34) as t:
            t.see("Reply to Third")
            t.idle()
            t.send("/review\r")
            t.see("Against a base branch")
            for keys, expected in steps:
                t.send(keys)
                t.see(expected)
            t.until(lambda s: codex.calls("review/start"))
            t.send("\x11")
            t.until(lambda s: "Quit" in s or t.process.poll() is not None)
            if t.process.poll() is None:
                t.send(DOWN + "\r")
        found = codex.calls("review/start")
        (home / "calls").write_text("")
        assert len(found) == 1 and found[0]["threadId"] == "main", found
        return found[0]["target"]

    # The usual base comes first, and Esc goes back one step.
    assert pick(
        ("\r", "Current branch  trunk"),
        ("\x1b", "Uncommitted changes"),
        ("\r", "zeta"),
        ("\r", "Review changes since main"),
    ) == dict(type="baseBranch", branch="main")
    assert pick(("\r", "zeta"), ("zet", "1 / 1"), ("\r", "Review changes since zeta")) == dict(
        type="baseBranch", branch="zeta"
    )
    assert pick((DOWN + "\r", "Review uncommitted changes")) == dict(type="uncommittedChanges")
    assert pick(
        (DOWN * 2 + "\r", "Lay the first stone"), ("quotes", "1 / 1"), ("\r", "Review commit " + sha[:7])
    ) == dict(type="commit", sha=sha, title='Fix "quotes" | bars')
    assert pick(
        (DOWN * 3 + "\r", "/review"), ("look at names\r", "Review instructions?"), (DOWN + "\r", "look at names")
    ) == dict(type="custom", instructions="look at names")


def denied(rid, action, why, **more):
    return dict(
        dict(
            threadId="main",
            turnId="live",
            startedAtMs=5,
            completedAtMs=9,
            reviewId=rid,
            targetItemId="cmd",
            decisionSource="agent",
            review=dict(status="denied", riskLevel="high", userAuthorization="low", rationale=why),
            action=action,
        ),
        **more,
    )


def approve_retry(binary, home):
    from host import Terminal

    codex = Codex(home, threads=dict(main=dict(turns=TALK)))
    end = "rm -rf build && " + "echo step && " * 12 + "echo end-of-it"
    with Terminal([binary, "resume", "main"], codex.env, columns=100, rows=34) as t:
        t.see("Reply to Third")
        t.idle()
        t.send("/approve\r")
        t.see("Nothing was refused")
        done = "item/autoApprovalReview/completed"
        codex.say(
            done,
            **denied(
                "r1",
                dict(type="writeStdin", approvalId="ap", processId="7", stdin="yes\n", cwd="/tmp/my dir"),
                "Types into a shell",
            ),
        )
        codex.say(
            done,
            **denied(
                "r2", dict(type="command", source="unifiedExec", command=end, cwd="/tmp"), "Deletes the build folder"
            ),
        )
        # Approved ones and those of a stranger are no business of this list.
        fine = denied("r3", dict(type="command", source="shell", command="true", cwd="/tmp"), "")
        codex.say(done, **dict(fine, review=dict(status="approved")))
        codex.say(done, **dict(fine, threadId="stranger"))
        codex.say("guardianWarning", threadId="main", message="All sent")
        t.see("All sent")
        t.send("/approve\r")
        s = t.see("Deletes the build folder")
        assert "Send input to terminal 7" in s and "1 / 2" in s, s
        t.send("\r")
        s = t.see("Approve one retry?")
        assert "end-of-it" in s and "Deletes the build folder" in s, s
        t.send("\r")
        t.see("1 / 2", absent="Approve one retry?")
        t.send("\x1b")
        t.idle(absent="Refused by automatic review")
        assert not codex.calls("thread/approveGuardianDeniedAction")
        codex.rules(
            threads=dict(main=dict(turns=TALK)),
            errors={"thread/approveGuardianDeniedAction": dict(code=-1, message="Not now")},
        )
        t.send("/approve\r\r")
        t.see("Approve one retry?")
        t.send(DOWN + "\r")
        t.see("Could not approve the retry. Not now")
        codex.rules(threads=dict(main=dict(turns=TALK)))
        for wait in ("Ask Codex to try again", "Send input to terminal 7\n"):
            t.send("/approve\r\r")
            t.see("Approve one retry?")
            t.send(DOWN + "\r")
            count = 1 if "Ask" in wait else 2
            t.until(lambda s, n=count: "Approve one retry?" not in s and s.count("You approved one retry") == n)
        t.send("/approve\r")
        t.see("Nothing was refused")
        t.send("\x11")
    sent = codex.calls("thread/approveGuardianDeniedAction")
    common = dict(
        target_item_id="cmd",
        turn_id="live",
        started_at_ms=5,
        completed_at_ms=9,
        status="denied",
        risk_level="high",
        user_authorization="low",
        decision_source="agent",
    )
    assert [x["threadId"] for x in sent] == ["main"] * 3 and sent[0] == sent[1]
    assert sent[1]["event"] == dict(
        common,
        id="r2",
        rationale="Deletes the build folder",
        action=dict(type="command", source="unified_exec", command=end, cwd="/tmp"),
    ), sent[1]
    assert sent[2]["event"] == dict(
        common,
        id="r1",
        rationale="Types into a shell",
        action=dict(type="write_stdin", approval_id="ap", process_id="7", stdin="yes\n", cwd="file:///tmp/my%20dir"),
    ), sent[2]


def export_file(binary, home):
    from host import Terminal

    stay_there(home)
    folder = home / "work"
    folder.mkdir()
    turns = TALK[:1] + [
        dict(
            id="two",
            status="completed",
            items=[
                dict(type="userMessage", id="u2", content=[dict(type="text", text="Build it")]),
                dict(
                    type="commandExecution",
                    id="c2",
                    command="make all",
                    status="failed",
                    aggregatedOutput="one\x1b[31m\n\ntwo\n",
                    exitCode=2,
                ),
                dict(type="agentMessage", id="a2", text="It **failed**"),
            ],
        )
    ]
    codex = Codex(home, threads=dict(main=dict(turns=turns)), cwd=dict(main=str(folder)))
    want = """# Codex conversation

## User

First

## Assistant

Reply to First

## User

Build it

## Activity

    make all  (failed)
    one[31m

    two

## Assistant

It **failed**
"""
    with Terminal([binary, "resume", "main"], codex.env, columns=100, rows=34) as t:
        t.see("It failed")
        t.idle()
        t.send("/export talk.md\r")
        t.see("Saved conversation to")
        path = folder / "talk.md"
        assert path.read_text() == want, path.read_text()
        assert path.stat().st_mode & 0o777 == 0o600
        # A name that is taken is never written over without asking.
        path.write_text("mine")
        t.send("/export talk.md\r")
        t.see("File already exists")
        t.send("\r")
        t.see("talk-2.md")
        t.send("\r")
        t.until(lambda s: (folder / "talk-2.md").exists())
        assert path.read_text() == "mine"
        t.idle(absent="Save conversation")
        t.send("/export talk.md\r")
        t.see("File already exists")
        path.write_text("changed meanwhile")
        t.send(DOWN + "\r")
        t.see("was not replaced")
        assert path.read_text() == "changed meanwhile"
        t.send("/export talk.md\r")
        t.see("File already exists")
        t.send(DOWN + "\r")
        t.until(lambda s: path.read_text() == want)
        t.send("/export\r")
        t.see("Copy to clipboard")
        t.send(DOWN + "\r")
        t.see("codex-session-main.md")
        t.send("\r")
        t.until(lambda s: (folder / "codex-session-main.md").exists())
        t.send("/export nowhere/x.md\r")
        t.see("Could not write this file")
        t.send("\x11")
    assert sorted(x.name for x in folder.iterdir()) == ["codex-session-main.md", "talk-2.md", "talk.md"]


TESTS = [
    review_targets,
    export_file,
    approve_retry,
    stale_rewind,
    unclear_rewind,
    failed_rewind,
    outside_revert,
    pasted_keys,
    bare_fork,
    other_folder,
    trust_question,
    change_folder,
    delete_for_good,
    worktrees,
    queue_waits,
    replace_goal,
    long_goal,
    outside_events,
    typed_model,
    start_flags,
    mcp_commands,
    plugin_changes,
    hook_trust,
    less_motion,
    keymap,
    model_refresh,
    default_model,
    large_thread,
    quick_opening,
    calm_opening,
    by_name,
    latest,
    choose_folder,
]


def run(binary, test):
    with tempfile.TemporaryDirectory() as home:
        try:
            test(binary, Path(home).resolve())
            return f"PASS  {test.__name__.replace('_', ' ')}", True
        except BaseException:  # noqa: BLE001 - every failure is printed
            return f"FAIL  {test.__name__}\n{traceback.format_exc()}", False


if __name__ == "__main__":
    if sys.argv[1] == "app-server":
        peer()
        sys.exit()
    binary = str(Path(sys.argv[1]).resolve())
    chosen = [f for f in TESTS if len(sys.argv) < 3 or f.__name__ in sys.argv[2:]]
    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(lambda f: run(binary, f), chosen))
    for text, _ in results:
        print(text)
    sys.exit(not all(ok for _, ok in results))

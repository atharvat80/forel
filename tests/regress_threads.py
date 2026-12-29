#!/usr/bin/env python3
"""The first message goes where the user sent it, against a scripted peer."""

import json
import os
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

from host import Terminal
from parity import DOWN, FAR, FOLDERS, TALK, Codex, git, leave, stay_there

NEWEST = "01a14e18-3338-7042-9283-db218d68faa6"


def said(turn):
    return [x.get("text") or x.get("path") for x in turn["input"]]


def done(codex, t, thread):
    codex.say("turn/completed", threadId=thread, turn=dict(id="live", status="completed"))
    t.idle()


def reply(codex, method, **result):
    """Answer the last request of a method that the peer was told to keep silent on."""
    calls = [json.loads(x) for x in (codex.home / "calls").read_text().splitlines()]
    rid = [x["id"] for x in calls if x.get("method") == method][-1]
    with open(codex.home / "say", "a") as f:
        f.write(json.dumps(dict(id=rid, **result)) + "\n")


def opened(thread, **more):
    return dict(
        dict(thread=dict(id=thread, turns=TALK), cwd=os.getcwd(), model="fixture", modelProvider="provider"), **more
    )


def saved_plan(home, thread, planning=True):
    revision = dict(key="plan/three/p", original="Old plan", text="Edited plan 7391")
    book = dict(version=3, submissions=[], planning=planning, revisions=[revision], comments=[], dialogues=[])
    (home / f"prefs.plan-{thread}").write_text(json.dumps(book))


def plan_first(binary, home):
    """The saved mode and plan are back before anything is sent by itself."""
    codex = Codex(home, threads=dict(main=dict(turns=TALK)))

    def check(thread="main", mode="plan", plans=1):
        (turn,) = codex.calls("turn/start")
        assert turn["threadId"] == thread and turn["collaborationMode"]["mode"] == mode, turn
        text = turn["input"][0]["text"]
        assert text.startswith("continue") and text.count("Edited plan 7391") == plans, turn
        done(codex, t, thread)
        leave(t)
        (home / "calls").write_text("")
        (home / "say").unlink()

    saved_plan(home, "main")
    with Terminal([binary, "resume", "main", "continue"], codex.env, columns=100, rows=34) as t:
        t.until(lambda s: codex.calls("turn/start"))
        check()
    # The same for Enter while it opens, first at the start and then later.
    codex.rules(silent=["thread/resume"])
    with Terminal([binary, "resume", FAR], codex.env, columns=100, rows=34) as t:
        saved_plan(home, FAR)
        t.until(lambda s: codex.calls("thread/resume"))
        t.send("continue\r")
        t.see("Sends when Codex is ready")
        reply(codex, "thread/resume", result=opened(FAR))
        t.until(lambda s: codex.calls("turn/start"))
        check(FAR)
    with Terminal([binary], codex.env, columns=100, rows=34) as t:
        t.idle()
        t.send(f"/resume {FAR}\r")
        t.until(lambda s: codex.calls("thread/resume"))
        t.send("continue\r")
        t.see("Sends when Codex is ready")
        reply(codex, "thread/resume", result=opened(FAR))
        t.until(lambda s: codex.calls("turn/start"))
        check(FAR)
    # A mode chosen in the meantime is newer than the saved one.
    for planning, mode in ((False, "plan"), (True, "default")):
        saved_plan(home, FAR, planning)
        with Terminal([binary, "resume", FAR], codex.env, columns=100, rows=34) as t:
            t.until(lambda s: codex.calls("thread/resume"))
            t.send("\x1b[Z" if mode == "plan" else "\x1b[Z\x1b[Z")
            t.send("continue\r")
            t.see("Sends when Codex is ready")
            reply(codex, "thread/resume", result=opened(FAR))
            t.until(lambda s: codex.calls("turn/start"))
            check(FAR, mode, 1 if mode == "plan" else 0)


def failed_open(binary, home):
    """What was sent to a conversation that never opened is kept once, to edit."""
    png = home / "a.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(20))
    refused(binary, home, png, "thread/resume", f"/resume {FAR}")
    refused(binary, home, png, "thread/start", "/new")


def refused(binary, home, png, method, command):
    codex = Codex(home, threads=dict(main=dict(turns=TALK)))
    (home / "calls").write_text("")
    with Terminal([binary, "resume", "main"], codex.env, columns=100, rows=34) as t:
        t.see("Reply to Third")
        t.idle()
        codex.rules(threads=dict(main=dict(turns=TALK)), silent=[method])
        before = len(codex.calls(method))
        t.send(command + "\r")
        t.until(lambda s: len(codex.calls(method)) > before)
        t.see("Connecting", absent="Reply to Third")
        t.send("see this")
        t.send(f"\x1b[200~{png}\x1b[201~")
        t.see("+  a.png")
        t.send("\r")
        t.see("Sends when Codex is ready")
        reply(codex, method, error=dict(code=-32600, message="refused"))
        t.see("Edit the recovered draft in /queue")
        t.see("Reply to Third")
        t.settle(quiet=0.2)
        assert not codex.calls("turn/start"), codex.calls("turn/start")
        t.send("/queue\r")
        screen = t.see("Recovered draft  1 img")
        assert screen.count("Recovered draft") == 1 and "Send now" not in screen, screen
        t.see("Remove", absent="Send now")
        t.send("\r")
        t.see("› see this")
        t.see("+  a.png")
        t.send("\r")
        t.until(lambda s: codex.calls("turn/start"))
        (turn,) = codex.calls("turn/start")
        text, sent = said(turn)
        assert turn["threadId"] == "main" and text == "see this", turn
        assert Path(sent).name == png.name and Path(sent).read_bytes() == png.read_bytes(), turn
        done(codex, t, "main")
        leave(t)
    (home / "say").unlink()


def closing(binary, home):
    """A closing conversation is read-only until Codex answers, and says so."""
    codex = Codex(home, threads=dict(main=dict(turns=TALK)))
    for tabs in (1, 2):
        for refused in (True, False):
            (home / "calls").write_text("")
            (home / "say").write_text("")
            codex.rules(threads=dict(main=dict(turns=TALK)), silent=["thread/unsubscribe"])
            with Terminal([binary, "resume", "main"], codex.env, columns=100, rows=34) as t:
                t.see("Reply to Third")
                t.idle()
                if tabs == 2:
                    t.send("/new\r")
                    t.see("What are we building?", absent="Connecting")
                    t.idle()
                # The keys behind the command arrive in the same read.
                t.send("/close\rlost")
                t.until(lambda s: codex.calls("thread/unsubscribe"))
                t.see("Closing…", absent="Connecting")
                t.send("typed 7391")
                t.send("\x1b[200~pasted 7391\x1b[201~")
                t.send("\r")
                screen = t.see("Nothing can be typed here")
                assert "7391" not in screen and "lost" not in screen, screen
                if refused:
                    reply(codex, "thread/unsubscribe", error=dict(code=-32600, message="still needed"))
                    screen = t.see("still needed", absent="Closing…")
                    assert "7391" not in screen, screen
                    t.send("kept 42")
                    t.see("› kept 42")
                    leave(t)
                    continue
                reply(codex, "thread/unsubscribe", result=dict(status="unsubscribed"))
                if tabs == 1:
                    t.until(lambda s: t.process.poll() is not None)
                    continue
                screen = t.see("Reply to Third", absent="Closing…")
                assert "7391" not in screen, screen
                assert not codex.calls("turn/start")
                leave(t)


def selectors(binary, home):
    """The list, a named session and the latest one exclude each other."""
    here = os.getcwd()
    codex = Codex(
        home,
        threads={x: dict(turns=TALK) for x in (FAR, NEWEST)},
        cwd={FAR: here, NEWEST: here},
        results={"thread/list": dict(data=[dict(id=NEWEST, name="Newest", cwd=here)])},
    )
    for open_ in ("resume", "fork"):
        for args in (
            ["--last", FAR, "continue"],
            [FAR, "--last", "continue"],
            [FAR, "continue", "--last"],
            ["--last", "--all", "Newest", "continue"],
            ["--last", "--", FAR, "continue"],
            ["--last", FAR],
        ):
            out = subprocess.run(
                [binary, open_, *args],
                env=codex.env,
                capture_output=True,
                text=True,
                timeout=10,
                stdin=subprocess.DEVNULL,
                check=False,
            )
            assert out.returncode == 2 and "--last or" in out.stdout, (open_, args, out)
    assert not codex.calls("initialize")
    for args, thread in (
        (["resume", "--last", "go on"], NEWEST),
        (["resume", "--last", "--all", "--", "go on"], NEWEST),
        (["resume", FAR, "go on"], FAR),
        (["resume", "--all", "Newest", "go on"], NEWEST),
        (["fork", "--last", "go on"], "new1"),
        (["fork", FAR, "go on"], "new1"),
    ):
        (home / "calls").write_text("")
        with Terminal([binary, *args], codex.env, columns=100, rows=34) as t:
            t.until(lambda s: codex.calls("turn/start"))
            done(codex, t, thread)
            leave(t)
        opened = codex.calls("thread/" + args[0])
        assert [x["threadId"] for x in opened] == [FAR if FAR in args else NEWEST], (args, opened)
        sent = codex.calls("turn/start")
        assert [(x["threadId"], said(x)) for x in sent] == [(thread, ["go on"])], (args, sent)
        (home / "say").unlink()


def own_provider(binary, home):
    """A branch starts from a session of the provider in use, although another one is newer."""
    here = os.getcwd()
    rows = [
        dict(id=NEWEST, name="Plans", cwd=here, modelProvider="other"),
        dict(id=FAR, name="Plans", cwd=here, modelProvider="provider"),
    ]
    codex = Codex(home, results={"thread/list": dict(data=rows)})
    for args, source in (
        (["fork", "--last", "go on"], FAR),
        (["fork", "Plans", "go on"], FAR),
        (["fork", NEWEST, "go on"], NEWEST),
        (["resume", "--last", "go on"], NEWEST),
    ):
        (home / "calls").write_text("")
        with Terminal([binary, *args], codex.env, columns=100, rows=34) as t:
            t.until(lambda s: codex.calls("turn/start"))
            assert [x["threadId"] for x in codex.calls("thread/" + args[0])] == [source], args
            done(codex, t, codex.calls("turn/start")[0]["threadId"])
            leave(t)
        (home / "say").unlink()
    # Going on with a session is possible with any provider, so both of them count.
    with Terminal([binary, "resume", "Plans", "go on"], codex.env, columns=100, rows=34) as t:
        t.see("Several sessions have this name")
        t.see("go on")
        leave(t)
    with Terminal([binary, "resume"], codex.env, columns=100, rows=34) as t:
        t.see("1 / 2")
        t.send("\x1b")
        t.idle(absent="Esc Close")
        leave(t)


def unconfirmed(binary, home):
    """The first prompt never goes to a session that is not the one in the list."""
    row = dict(id=NEWEST, name="Plans", cwd=os.getcwd())
    listed = {"thread/list": dict(data=[row])}
    paged = {"thread/list": dict(data=[row], nextCursor="2026-01-02T03:04:05Z")}
    codex = Codex(home)
    for args, rules, why in (
        (["Plans"], dict(results=listed, read={NEWEST: dict(name="Release")}), "is out of date"),
        (["Plans"], dict(results=listed, read={NEWEST: dict(id=FAR)}), "is out of date"),
        (["Plans"], dict(results=paged), "only one session"),
        (["--last"], dict(results=listed, read={NEWEST: dict(name="Release")}), "could not be confirmed"),
        ([NEWEST], dict(results=listed, read={NEWEST: dict(id=FAR)}), "another session"),
        (
            [NEWEST],
            dict(results=listed, threads={NEWEST: dict(id=FAR, turns=TALK)}, read={NEWEST: dict(id=NEWEST)}),
            "another",
        ),
    ):
        for method in ("resume", "fork"):
            if method == "fork" and "threads" in rules:
                continue
            (home / "calls").write_text("")
            codex.rules(**rules)
            with Terminal([binary, method, *args, "go on"], codex.env, columns=150, rows=34) as t:
                t.see(why)
                t.see("go on")
                assert not codex.calls("turn/start") and not codex.calls("thread/fork"), (method, args)
                assert "threads" in rules or not codex.calls("thread/resume"), (method, args)
                leave(t)


def list_everywhere(binary, home):
    """--all lists every folder, although the setting names this project."""
    rows = dict(data=[dict(id="far", name="Far work", cwd="/far/away"), dict(id="next", name="Near", cwd="/near")])
    codex = Codex(home, results={"thread/list": dict(rows, nextCursor="2")}, threads=dict(far=dict(turns=TALK)))
    (home / "prefs").write_text(json.dumps(dict(version=3, values=["scope=Project"])))
    whole = lambda: len([x for x in codex.calls("thread/list") if x["limit"] == 60 and not x.get("searchTerm")])
    for open_ in ("resume", "fork"):
        (home / "calls").write_text("")
        with Terminal([binary, open_, "--all"], codex.env, columns=100, rows=34) as t:
            t.see("/far/away")
            t.see("Fork a session" if open_ == "fork" else "Resume")
            t.send("Near")
            t.until(lambda s: [x for x in codex.calls("thread/list") if x.get("searchTerm") == "Near"])
            # The whole list is asked for again, and starts at its first row.
            before = whole()
            t.send("\x15")
            t.until(lambda s, n=before: whole() > n)
            t.see("Load more")
            t.idle()
            t.send(DOWN + DOWN + "\r")
            t.until(lambda s: [x for x in codex.calls("thread/list") if x.get("cursor") == "2"])
            asked = [x for x in codex.calls("thread/list") if x["limit"] == 60]
            assert {x["cwd"] for x in asked} == {None}, asked
            # A list opened later follows the setting again.
            t.send("\x1b")
            t.idle(absent="Esc Close")
            (home / "calls").write_text("")
            t.send("/resume\r")
            t.until(lambda s: [x for x in codex.calls("thread/list") if x["limit"] == 60])
            asked = [x["cwd"] for x in codex.calls("thread/list") if x["limit"] == 60]
            assert asked == [os.getcwd()], asked
            t.see("Near")
            t.send("\x1b")
            t.idle(absent="Esc Close")
            leave(t)
    assert "scope=Project" in (home / "prefs").read_text()


def delete_main(t):
    t.idle()
    t.send("/delete\r")
    t.see("Delete this conversation?")
    t.send(DOWN + "\r")


def side_list_fails(binary, home):
    """Side chats that Codex cannot list are not deleted along, so nothing is."""
    threads = dict(main=dict(name="Old plans", turns=TALK))
    codex = Codex(home, threads=threads)
    with Terminal([binary, "resume", "main"], codex.env, columns=120, rows=34) as t:
        t.see("Reply to Third")
        codex.rules(threads=threads, errors={"thread/list": dict(code=-32603, message="index broken")})
        delete_main(t)
        t.see("Not deleted. Codex did not list its side chats: index broken")
        t.see("Reply to Third")
        # An answer without a list is no list either.
        codex.rules(threads=threads, results={"thread/list": dict()})
        delete_main(t)
        t.until(lambda s: s.count("Not deleted. Codex did not list its side chats") == 3)
        assert not codex.calls("thread/delete")
        t.idle()
        t.send("hello\r")
        t.until(lambda s: codex.calls("turn/start"))
        done(codex, t, "main")
        leave(t)


def no_successor(binary, home):
    """After a deletion there is a place to go on from, whatever Codex says."""
    threads = dict(main=dict(name="Old plans", turns=TALK), new1=dict(turns=TALK[:1]))
    failing = {"thread/start": dict(code=-32603, message="no room")}
    codex = Codex(home)
    for command in ("delete", "archive"):
        for again in ("hello", "/new", f"/resume {FAR}"):
            (home / "calls").write_text("")
            (home / "say").write_text("")
            codex.rules(threads=threads, errors=failing)
            with Terminal([binary, "resume", "main"], codex.env, columns=120, rows=34) as t:
                t.see("Reply to Third")
                if command == "delete":
                    delete_main(t)
                else:
                    t.idle()
                    t.send("/archive\r")
                    t.see("Archive")
                    t.send(DOWN + "\r")
                t.see("No new conversation   no room", absent="Reply to Third")
                t.see("Send a message to start a new conversation")
                t.idle()
                t.send("/delete\r")
                t.see("There is no conversation")
                t.send("\x15keep me\r")
                t.until(lambda s: len(codex.calls("thread/start")) == 2)
                t.see("No new conversation   no room")
                t.see("› keep me")
                codex.rules(threads=threads)
                t.send("\x15" + again + "\r")
                if again == "hello":
                    t.until(lambda s: codex.calls("turn/start"))
                    (turn,) = codex.calls("turn/start")
                    assert turn["threadId"] == "new1" and said(turn) == ["hello"], turn
                    done(codex, t, "new1")
                elif again == "/new":
                    t.see("Reply to First")
                else:
                    t.until(lambda s: codex.calls("thread/resume")[1:])
                t.see("Ask Codex", absent=" open")
                assert not codex.calls("thread/delete")[1:]
                leave(t)
    # With another conversation open, that one takes over, and a draft is kept.
    (home / "calls").write_text("")
    codex.rules(threads=dict(threads, **{FAR: dict(turns=TALK[:2])}), silent=["thread/start"])
    with Terminal([binary, "resume", FAR], codex.env, columns=120, rows=34) as t:
        t.see("Reply to Second")
        t.idle()
        t.send("/resume main\r")
        t.see("Reply to Third")
        delete_main(t)
        t.until(lambda s: codex.calls("thread/start"))
        t.send("typed early")
        t.see("typed early")
        reply(codex, "thread/start", error=dict(code=-32603, message="no room"))
        t.see("No new conversation   Edit the recovered draft in /queue")
        t.see("Reply to Second", absent="Reply to Third")
        leave(t)


def next_mode(binary, home):
    """A mode chosen while the next conversation opens belongs to that one."""
    codex = Codex(home)
    notes = home / "prefs.plan-main"
    for command in ("delete", "archive"):
        for name in ("calls", "say"):
            (home / name).write_text("")
        saved_plan(home, "main", planning=False)
        before = notes.read_text()
        codex.rules(threads=dict(main=dict(name="Old plans", turns=TALK)), silent=["thread/start"])
        with Terminal([binary, "resume", "main"], codex.env, columns=120, rows=34) as t:
            t.see("Reply to Third")
            if command == "delete":
                delete_main(t)
            else:
                t.idle()
                t.send("/archive\r")
                t.see("Archive")
                t.send(DOWN + "\r")
            t.until(lambda s: codex.calls("thread/start"))
            t.send("\x1b[Z")
            t.see("Plan ")
            t.send("only a plan\r")
            t.see("Sends when Codex is ready")
            reply(codex, "thread/start", result=opened("new1"))
            t.until(lambda s: codex.calls("turn/start"))
            (turn,) = codex.calls("turn/start")
            assert turn["threadId"] == "new1" and turn["collaborationMode"]["mode"] == "plan", turn
            done(codex, t, "new1")
            leave(t)
        if command == "delete":
            assert not notes.exists(), notes.read_text()
        else:
            assert notes.read_text() == before


def access_first(binary, home):
    """A review and a goal run with the access that was just chosen, or not at all."""
    codex = Codex(home)
    waits_for_access(binary, codex, "/review look at errors", "review/start")
    waits_for_access(binary, codex, "/goal Ship it", "thread/goal/get")


def waits_for_access(binary, codex, command, method):
    update = "thread/settings/update"
    lists = {"permissionProfile/list": dict(data=[dict(id=":read-only", allowed=True)]), update: {}}
    refused = {update: dict(code=-32600, message="managed by your company")}
    (codex.home / "calls").write_text("")

    def start(t):
        t.send(command + "\r")
        if method == "review/start":
            t.see("Review instructions?")
            t.send(DOWN + "\r")

    codex.rules(threads=dict(main=dict(turns=TALK)), results=lists, errors=refused)
    with Terminal([binary, "resume", "main"], codex.env, columns=130, rows=34) as t:
        t.see("Reply to Third")
        t.idle()
        t.send("/permissions :read-only\r")
        t.see("Permission profile  :read-only")
        t.idle()
        start(t)
        t.see("Not started. Your permissions were not accepted: managed by your company")
        t.see("› " + command)
        assert not codex.calls(method)
        codex.rules(threads=dict(main=dict(turns=TALK)), results=lists)
        t.send("\x15")
        start(t)
        t.until(lambda s: codex.calls(method))
        assert codex.calls(update) == [dict(threadId="main", permissions=":read-only")] * 2, codex.calls(update)
        leave(t)


def odd_names(binary, home):
    """A name is never taken for a step of this program."""
    codex = Codex(home, threads=dict(main=dict(name="Old plans", turns=TALK)), results={"thread/name/set": {}})
    with Terminal([binary, "resume", "main"], codex.env, columns=120, rows=34) as t:
        t.see("Reply to Third")
        for name in ("rewind", "agent/x", "select/x", "delete", "thread"):
            t.idle()
            t.send(f"/rename {name}\r")
            t.see("Thread renamed")
            t.see(name)
            # Anything still open would hold this back.
            t.send("hello\r")
            t.until(lambda s: codex.calls("turn/start"))
            done(codex, t, "main")
            t.idle()
            (home / "calls").write_text("")
        leave(t)


def first_name(binary, home):
    """The first message names a thread in the background, and the list keeps its order."""
    hidden = dict(sandbox=dict(type="readOnly"))
    codex = Codex(
        home,
        threads=dict(new1=dict(), new2=dict(ephemeral=True), new3=dict()),
        reply=dict(new2=hidden),
        results={
            "thread/name/set": {},
            "config/read": dict(config=dict(mcp_servers=dict(db={}))),
            "model/list": dict(data=[dict(model="fixture"), dict(model="gpt-6.1-terra")]),
        },
    )
    with Terminal([binary], codex.env, columns=120, rows=34) as t:
        t.idle()
        t.send("please fix the login bug\r")
        t.until(lambda s: codex.calls("turn/start"))
        text = [dict(type="text", text="please fix the login bug")]
        codex.say("item/completed", threadId="new1", turnId="live", item=dict(type="userMessage", id="m", content=text))
        t.until(lambda s: len(codex.calls("turn/start")) == 2)
        start, ask = codex.calls("thread/start")[1], codex.calls("turn/start")[1]
        assert start["model"] == "gpt-6.1-terra" and start["ephemeral"] and start["sandbox"] == "read-only", start
        assert start["config"]["mcp_servers"] == dict(db=dict(enabled=False)), start
        assert ask["threadId"] == "new2" and ask["effort"] == "low", ask
        title = json.dumps(dict(title="Fix the login bug"))
        codex.say("item/completed", threadId="new2", turnId="live", item=dict(type="agentMessage", id="n", text=title))
        codex.say("turn/completed", threadId="new2", turn=dict(id="live", status="completed"))
        t.until(lambda s: codex.calls("thread/name/set"))
        assert codex.calls("thread/name/set") == [dict(threadId="new1", name="Fix the login bug")]
        assert dict(threadId="new2") in codex.calls("thread/unsubscribe")
        # The thread's own turn never stopped, and nothing was said about the name.
        screen = t.see("Fix the login bug")
        assert title not in screen and "renamed" not in screen, screen
        t.see("Working")
        done(codex, t, "new1")

        def rows(screen):
            lines = [x[:28] for x in screen.splitlines()]
            return [next(i for i, x in enumerate(lines) if name in x) for name in ("Fix the", "+ New")]

        before = rows(t.screen())
        t.click(4, before[1])
        t.see("New conversation")
        after = rows(t.screen())
        # The new one is listed last, right above the button that made it.
        assert after[0] == before[0] and after[1] == before[1] + 1, (before, after)
        t.click(4, after[0])
        t.see("please fix the login bug")
        assert rows(t.screen()) == after
        # The title in the header leads to the actions, with the name filled in.
        lines = t.screen().splitlines()
        y = next(i for i, x in enumerate(lines) if "Fix the login bug" in x[28:])
        t.click(lines[y].index("Fix the login bug", 28), y)
        t.see("Copy thread ID")
        t.send("\r")
        t.see("↵ Rename")
        t.send(" now\r")
        t.until(lambda s: len(codex.calls("thread/name/set")) == 2)
        assert codex.calls("thread/name/set")[1] == dict(threadId="new1", name="Fix the login bug now")
        leave(t)


def workspace_routing(binary, home):
    """Routing can finish after both startup lists are on screen."""
    row = dict(id=FAR, name="Earlier work", cwd=os.getcwd())
    model = dict(model="fixture", serviceTiers=[dict(name="Fast", id="priority")])
    codex = Codex(home, results={"thread/list": dict(data=[row]), "model/list": dict(data=[model])})
    with Terminal([binary], codex.env, columns=160, rows=50) as t:
        t.see("Earlier work")
        t.see("Fast mode")
        before = len(t.raw)
        codex.rules(silent=["thread/list", "model/list"])
        codex.say("account/updated", authMode="chatgpt", planType="plus", reason="workspaceRoutingReady")
        # A later notification tells us Forel has processed the first one.
        usage = dict(last=dict(totalTokens=4200), modelContextWindow=10000)
        codex.say("thread/tokenUsage/updated", threadId="new1", tokenUsage=usage)
        screen = t.see("42%")
        assert "Earlier work" in screen and "Fast mode" in screen, screen
        assert "Loading…".encode() not in t.raw[before:]
        assert len(codex.calls("thread/list")) == len(codex.calls("model/list")) == 1
        leave(t)


def own_account(binary, home):
    """Lists hold the sessions of the current account, in one folder or in all of them."""
    row = dict(id=FAR, name="Old plans", cwd=os.getcwd())
    codex = Codex(home, threads={FAR: dict(turns=TALK)}, results={"thread/list": dict(data=[row], nextCursor="2")})

    def asked(limit):
        return [x for x in codex.calls("thread/list") if x["limit"] == limit]

    for args in (["--last"], ["--last", "--all"]):
        with Terminal([binary, "resume", *args], codex.env, columns=100, rows=34) as t:
            t.see("Reply to Third")
            leave(t)
        assert asked(1)[-1]["currentAccountOnly"] is True and (asked(1)[-1]["cwd"] is None) == ("--all" in args), asked(
            1
        )
    (home / "calls").write_text("")
    with Terminal([binary, "resume", "--all"], codex.env, columns=150, rows=34) as t:
        t.see("Load more")
        t.send(DOWN + "\r")
        t.until(lambda s: len(asked(60)) > 1)
        t.send("\x1b")
        t.idle(absent="Esc Close")
        t.until(lambda s: asked(30))
        listed = asked(60) + asked(30)
        assert all(x["currentAccountOnly"] is True for x in listed), listed
        leave(t)
    # A name finds a session of any account, as an ID does.
    (home / "calls").write_text("")
    codex.rules(threads={FAR: dict(turns=TALK)}, results={"thread/list": dict(data=[row])})
    with Terminal([binary, "resume", "Old plans"], codex.env, columns=100, rows=34) as t:
        t.see("Reply to Third")
        assert asked(100) and not any("currentAccountOnly" in x for x in asked(100)), asked(100)
        leave(t)


def real_folders(binary, home):
    """Two folders are one if they are the same on disk, not if their names look alike."""
    one, alias = home / "one", home / "alias"
    one.mkdir(), alias.symlink_to(one)

    def start(folder, *args):
        return ["sh", "-c", 'cd "$1" && shift && exec "$@"', "sh", str(folder), binary, *args]

    # There is no /private/usr, so nothing says that it is this folder.
    for setting, picks in (("Ask", "\r"), ("Ask", DOWN + "\r"), ("Current", "")):
        (home / "prefs").write_text(json.dumps(dict(version=3, values=[f"resumeFolder={setting}"])))
        (home / "calls").write_text("")
        codex = Codex(home, threads={FAR: dict(turns=TALK)}, cwd={FAR: "/private/usr"})
        with Terminal(start("/usr", "resume", FAR), codex.env, columns=100, rows=34) as t:
            if picks:
                screen = t.see(FOLDERS)
                assert "/private/usr" in screen, screen
                assert not codex.calls("thread/resume")
                t.send(picks)
            t.see("Reply to Third")
            (asked,) = codex.calls("thread/resume")
            assert asked.get("cwd") == (None if picks == "\r" else "/usr"), (setting, picks, asked)
            if picks == "\r":
                t.idle()
                t.send("/new\r")
                t.see("There is no folder")
                assert not codex.calls("thread/start")
            leave(t)
    # One folder under several names needs no question.
    (home / "prefs").unlink()
    codex = Codex(home)
    for name in (str(alias), f"{one}/", f"{alias}/"):
        (home / "calls").write_text("")
        codex.rules(threads={FAR: dict(turns=TALK)}, cwd={FAR: name})
        with Terminal(start(one, "resume", FAR), codex.env, columns=100, rows=34) as t:
            screen = t.see("Reply to Third")
            (asked,) = codex.calls("thread/resume")
            assert FOLDERS not in screen and "cwd" not in asked, asked
            t.idle()
            read = lambda: [x["cwd"] for x in codex.calls("config/read") if x.get("cwd")]
            # Its trust was looked up to open it. After that it counts as this folder.
            assert read() == [str(one.resolve())], read()
            t.send("/new\r")
            t.until(lambda s: codex.calls("thread/start"))
            assert codex.calls("thread/start") == [{}], codex.calls("thread/start")
            assert len(read()) == 1, read()
            t.see("What are we building?")
            leave(t)


def checked_move(binary, home):
    """The original is let go only for a copy with the same access in the right folder."""
    stay_there(home)
    near, far = home / "near", (home / "far").resolve()
    near.mkdir(), far.mkdir()
    near = near.resolve()

    def settings(folder, **more):
        return dict(
            dict(
                approvalPolicy="on-request",
                approvalsReviewer="user",
                activePermissionProfile=dict(id=":workspace"),
                sandbox=dict(type="workspaceWrite", networkAccess=False, writableRoots=[]),
                runtimeWorkspaceRoots=[str(folder)],
            ),
            **more,
        )

    trusted = {"config/read": dict(config=dict(projects={str(x): dict(trust_level="trusted") for x in (near, far)}))}
    codex = Codex(home)

    def rules(threads=None, silent=(), **more):
        copy = dict(turns=TALK)
        codex.rules(
            threads=dict(dict(main=dict(turns=TALK), new1=copy), **(threads or {})),
            cwd=dict(main=str(near)),
            reply=dict(main=settings(near), new1=settings(far, **more)),
            results=trusted,
            silent=silent,
        )

    open_net = dict(type="workspaceWrite", networkAccess=True, writableRoots=[])
    for more, why in (
        (dict(runtimeWorkspaceRoots=[str(far), str(near)]), "also work in"),
        (dict(runtimeWorkspaceRoots=[str(near)]), "also work in"),
        (dict(approvalPolicy="never"), "ask for approval differently"),
        (dict(approvalsReviewer="auto_review"), "another reviewer"),
        (dict(activePermissionProfile=dict(id=":danger-full-access")), "could change: Everything"),
        (dict(sandbox=open_net), "could use the network"),
        (dict(sandbox=dict(open_net, networkAccess=False, writableRoots=["/other"])), "also change /other"),
        (dict(runtimeWorkspaceRoots=[]), "which folders it works in"),
        (dict(cwd=str(near)), "instead"),
        (dict(), ""),
    ):
        (home / "calls").write_text("")
        (home / "say").write_text("")
        elsewhere = "cwd" in more
        rules(silent=["thread/fork"] if elsewhere else [], **more)
        with Terminal([binary, "resume", "main"], codex.env, columns=130, rows=34) as t:
            t.see("Reply to Third")
            t.idle()
            t.send(f"/cd {far}\r")
            if elsewhere:
                # A draft for the new place is not sent to the old one.
                t.until(lambda s: codex.calls("thread/fork"))
                t.send("typed early")
                t.see("typed early")
                copy = dict(
                    settings(far), thread=dict(id="new1", turns=TALK), model="fixture", modelProvider="provider"
                )
                reply(codex, "thread/fork", result=dict(copy, **more))
            if not why:
                t.see("Working in far now")
                t.until(lambda s: codex.calls("thread/unsubscribe"))
                assert codex.calls("thread/unsubscribe") == [dict(threadId="main")] and not codex.calls(
                    "thread/archive"
                )
                leave(t)
                continue
            t.see("Stayed in this folder.")
            t.see(why)
            t.until(lambda s: codex.calls("thread/archive"))
            for method in ("thread/unsubscribe", "thread/archive"):
                assert codex.calls(method) == [dict(threadId="new1")], codex.calls(method)
            if elsewhere:
                t.send("/queue\r")
                t.see("Recovered draft")
                t.see("typed early")
                t.send("\x1b")
                t.idle(absent="Esc Close")
                leave(t)
                continue
            t.send("still here\r")
            t.until(lambda s: codex.calls("turn/start"))
            assert codex.calls("turn/start")[0]["threadId"] == "main"
            done(codex, t, "main")
            leave(t)


def checked_fork(binary, home):
    """A branch that could do more than its original is given up, under any profile name."""
    here = os.getcwd()

    def settings(*more):
        return dict(
            approvalPolicy="on-request",
            approvalsReviewer="user",
            activePermissionProfile=dict(id=":workspace"),
            sandbox=dict(type="workspaceWrite", networkAccess=False, writableRoots=list(more)),
            runtimeWorkspaceRoots=[here],
        )

    codex = Codex(home)
    for more in (["/other"], []):
        (home / "calls").write_text("")
        codex.rules(
            threads={x: dict(turns=TALK) for x in ("main", "new1")},
            reply=dict(main=settings(), new1=settings(*more)),
        )
        with Terminal([binary, "resume", "main"], codex.env, columns=130, rows=34) as t:
            t.see("Reply to Third")
            t.idle()
            t.send("/fork\r")
            if more:
                t.see("Not forked. Codex could also change /other")
                t.until(lambda s: codex.calls("thread/archive"))
                for method in ("thread/unsubscribe", "thread/archive"):
                    assert codex.calls(method) == [dict(threadId="new1")], codex.calls(method)
            else:
                t.see("○ First")
                assert not codex.calls("thread/unsubscribe") and not codex.calls("thread/archive")
            t.idle()
            t.send("go on\r")
            t.until(lambda s: codex.calls("turn/start"))
            thread = "main" if more else "new1"
            assert codex.calls("turn/start")[0]["threadId"] == thread
            done(codex, t, thread)
            leave(t)
        (home / "say").unlink()


def first_trust(binary, home):
    """However a conversation is opened, its folder needs a decision before the first prompt goes out."""
    stay_there(home)
    far = (home / "far").resolve()
    far.mkdir()
    git(far, "init", "-q")
    row = dict(id=FAR, name="Old plans", cwd=str(far))
    codex = Codex(home)
    trust, open_calls = "Trust this folder?", ("thread/start", "thread/resume", "thread/fork")
    opened = lambda: [x for method in open_calls for x in codex.calls(method)]

    def rules(**levels):
        projects = {str(far): dict(trust_level=x) for x in levels.values()}
        codex.rules(
            threads={x: dict(turns=TALK) for x in (FAR, "new1")},
            cwd={FAR: str(far)},
            results={"thread/list": dict(data=[row]), "config/read": dict(config=dict(projects=projects))},
        )

    def start(*args):
        for name in ("calls", "say"):
            (home / name).write_text("")
        command = ["sh", "-c", 'cd "$1" && shift && exec "$@"', "sh", str(home), binary, *args]
        return Terminal(command, codex.env, columns=110, rows=34)

    # The app starts in a folder that is trusted, and the one it opens is not.
    # The peer trusts the folder it runs in, so -C is on its own below.
    for args in (["resume", FAR], ["fork", FAR], ["resume", "Old plans"], ["resume", "--last", "--all"]):
        rules()
        with start(*args, "go on") as t:
            t.see(trust)
            t.see("/far")
            assert not opened() and not codex.calls("config/value/write"), args
            t.send("\x1b")
            t.see("The folder was not opened", absent=trust)
            t.see("› go on")
            t.idle()
            assert not opened() and not codex.calls("config/value/write") and not codex.calls("turn/start"), args
            # It is still a place to work from, and the prompt goes where it is sent.
            t.send("\r")
            t.until(lambda s: codex.calls("turn/start"))
            (turn,) = codex.calls("turn/start")
            assert codex.calls("thread/start") == [{}] and turn["threadId"] == "new1" and said(turn) == ["go on"], turn
            done(codex, t, "new1")
            leave(t)
        with start(*args, "go on") as t:
            t.see(trust)
            t.send(DOWN + "\r")
            t.until(lambda s: codex.calls("turn/start"))
            (saved,) = codex.calls("config/value/write")
            assert (saved["keyPath"], saved["value"]) == (f'projects."{far}".trust_level', "trusted"), saved
            assert len(opened()) == len(codex.calls("turn/start")) == 1, args
            done(codex, t, codex.calls("turn/start")[0]["threadId"])
            leave(t)
        rules(far="untrusted")
        with start(*args, "go on") as t:
            t.see("Open this untrusted folder?")
            assert not opened(), args
            t.send("\r")
            t.until(lambda s: codex.calls("turn/start"))
            assert not codex.calls("config/value/write"), args
            done(codex, t, codex.calls("turn/start")[0]["threadId"])
            leave(t)
        rules(far="trusted")
        with start(*args, "go on") as t:
            t.until(lambda s: codex.calls("turn/start"))
            assert trust not in t.screen() and not codex.calls("config/value/write"), args
            done(codex, t, codex.calls("turn/start")[0]["threadId"])
            leave(t)


def launch_trust(binary, home):
    """The folder Forel starts in is asked about like any other, and a list of sessions opens first."""
    stay_there(home)
    far, near = (home / "far").resolve(), (home / "near").resolve()
    far.mkdir(), near.mkdir()
    row = dict(id=FAR, name="Old plans", cwd=str(near))
    codex = Codex(home)
    trust = "Trust this folder?"
    codex.rules(
        threads={x: dict(turns=TALK) for x in (FAR, "new1")},
        cwd={FAR: str(near)},
        undecided=True,
        results={
            "thread/list": dict(data=[row]),
            "config/read": dict(config=dict(projects={str(near): dict(trust_level="trusted")})),
        },
    )

    def start(*args, folder=far):
        for name in ("calls", "say"):
            (home / name).write_text("")
        command = ["sh", "-c", 'cd "$1" && shift && exec "$@"', "sh", str(folder), binary, *args]
        return Terminal(command, codex.env, columns=110, rows=34)

    for args, folder in ((["go on"], far), (["-C", str(far), "go on"], home)):
        for answer in ("\r", "\x1b", DOWN + "\r"):
            with start(*args, folder=folder) as t:
                t.see(trust)
                t.see("/far")
                assert not codex.calls("thread/start") and not codex.calls("config/value/write")
                t.send(answer)
                if not answer.startswith(DOWN):
                    t.see("The folder was not opened", absent=trust)
                    t.see("› go on")
                    t.idle()
                    assert not codex.calls("thread/start") and not codex.calls("config/value/write")
                    # Sending it asks once more.
                    t.send("\r")
                    t.see(trust)
                    t.send(DOWN + "\r")
                t.until(lambda s: codex.calls("turn/start"))
                (turn,) = codex.calls("turn/start")
                assert said(turn) == ["go on"] and codex.calls("thread/start") == [{}], turn
                assert len(codex.calls("config/value/write")) == 1
                done(codex, t, "new1")
                leave(t)
    png = home / "a.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(8))
    # The image goes to the session that is picked. Its folder is the one that counts.
    with start("resume", "--all", "-i", str(png)) as t:
        t.see("Old plans")
        assert trust not in t.screen() and not codex.calls("thread/start")
        t.send("\r")
        t.until(lambda s: codex.calls("turn/start"))
        assert codex.calls("turn/start")[0]["threadId"] == FAR and not codex.calls("thread/start")
        done(codex, t, FAR)
        leave(t)
    # Without a choice it waits, and a new conversation needs the decision.
    with start("resume", "--all", "-i", str(png)) as t:
        t.see("Old plans")
        t.send("\x1b")
        t.see("Send a message to start a new conversation")
        t.idle()
        assert not codex.calls("turn/start")
        t.send("look\r")
        t.see(trust)
        t.send("\x1b")
        t.see("The folder was not opened", absent=trust)
        assert not codex.calls("turn/start") and not codex.calls("thread/start")
        leave(t)


def blank_move(binary, home):
    """A new conversation takes the settings of its folder, but never more access without a word."""
    far = (home / "far").resolve()
    far.mkdir()
    ask = dict(approvalPolicy="on-request", approvalsReviewer="user")
    codex = Codex(
        home,
        reply={
            f"new{i}": dict(ask, activePermissionProfile=dict(id=x))
            for i, x in ((1, ":read-only"), (2, ":danger-full-access"))
        },
        results={
            "config/read": dict(config=dict(projects={str(far): dict(trust_level="trusted")})),
            "permissionProfile/list": dict(data=[dict(id=":workspace", allowed=True)]),
        },
    )
    with Terminal([binary], codex.env, columns=130, rows=34) as t:
        t.idle()
        t.send(f"/cd {far}\r")
        t.see("Working in far now. Can still change: Nothing")
        t.send("hello\r")
        t.until(lambda s: codex.calls("turn/start"))
        (turn,) = codex.calls("turn/start")
        assert (turn["threadId"], turn["permissions"]) == ("new2", ":read-only"), turn
        done(codex, t, "new2")
        leave(t)
    (home / "say").unlink()
    # What was chosen here has to hold there.
    with Terminal([binary], codex.env, columns=130, rows=34) as t:
        t.idle()
        t.send("/permissions :workspace\r")
        t.see("Permission profile  :workspace")
        t.idle()
        t.send(f"/cd {far}\r")
        t.see("Stayed in this folder. Codex could change: Everything")
        t.until(lambda s: len(codex.calls("thread/unsubscribe")) == 2)
        assert codex.calls("thread/unsubscribe")[1] == dict(threadId="new2") and not codex.calls("thread/archive")
        leave(t)


def untrusted_source(binary, home):
    """No worktree is made from a folder that the user does not trust."""
    stay_there(home)
    repo = home / "app"
    repo.mkdir()
    repo = repo.resolve()
    git(repo, "init", "-q")
    (repo / "a.txt").write_text("one\n")
    (repo / "sub").mkdir()
    (repo / "sub/b.txt").write_text("two\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "first")
    codex = Codex(home)
    for folder, levels, made in (
        (repo, {repo: "untrusted"}, False),
        (repo / "sub", {repo: "untrusted"}, False),
        (repo / "sub", {repo: "trusted", repo / "sub": "untrusted"}, False),
        (repo / "sub", {repo: "untrusted", repo / "sub": "trusted"}, True),
    ):
        (home / "calls").write_text("")
        projects = {str(path): dict(trust_level=level) for path, level in levels.items()}
        codex.rules(
            threads=dict(main=dict(turns=TALK), new1=dict(turns=TALK)),
            cwd=dict(main=str(folder)),
            results={"config/read": dict(config=dict(projects=projects))},
        )
        with Terminal([binary, "resume", "main"], codex.env, columns=120, rows=34) as t:
            if not made:
                t.see("Open this untrusted folder?")
                assert not codex.calls("thread/resume")
                t.send("\r")
            t.see("Reply to Third")
            t.idle()
            t.send("/worktree\r")
            t.see("Continue this conversation")
            t.send("\r")
            if made:
                t.until(lambda s: codex.calls("thread/fork"))
            else:
                t.see("The worktree was not created")
                t.see("You marked this folder as untrusted")
                assert not (home / "worktrees").exists() and not codex.calls("thread/fork")
            t.idle()
            leave(t)


def used_worktree(binary, home):
    """A worktree is not deleted under a conversation that knows it by another name."""
    repo, pool, alias = home / "app", home / "worktrees", home / "alias"
    repo.mkdir()
    git(repo, "init", "-q")
    (repo / "a.txt").write_text("one\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "first")

    def job(*args):
        command = [binary, "--worktree-worker", *map(str, args)]
        return json.loads(subprocess.run(command, check=True, capture_output=True, text=True, timeout=30).stdout)

    made = job("create", repo, pool, "")
    alias.symlink_to(made["root"])
    issue = job("remove", repo, pool, made["root"], home / "gone", alias)["issue"]
    assert "conversation works there" in issue and Path(made["root"]).exists(), issue
    assert job("remove", repo, pool, made["root"], home / "gone")["issue"] == "" and not Path(made["root"]).exists()


def exact_words(binary, home):
    """Only a whole reserved word is one, and a comma can be part of a file's name."""
    names = ("a.png", "b.png", "scan,final.png")
    a, b, scan = (str(home / x) for x in names)
    for x in (a, b, scan):
        Path(x).write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(8))
    codex = Codex(home)

    def run(*args):
        return subprocess.run(
            [binary, *args],
            env=codex.env,
            capture_output=True,
            text=True,
            timeout=10,
            stdin=subprocess.DEVNULL,
            check=False,
        )

    for args, why in (
        (["archive"], "codex archive"),
        (["-m", "x", "login"], "codex login"),
        (["-i", f"{a},{home}/none.png", "--", "look"], "none.png: Image missing"),
    ):
        out = run(*args)
        assert out.returncode == 2 and why in out.stdout, (args, out)
    assert "cannot run" not in run("login").stdout
    for args, sent in (
        (["login|logout"], ["login|logout"]),
        (["--", "archive"], ["archive"]),
        (["-i", scan, "--", "look"], ["look", scan]),
        (["-i", f"{a},{b}", "--", "look"], ["look", a, b]),
        (["-i", a, f"--image={scan}", "-i", b, "--", "look"], ["look", a, scan, b]),
        (["-i", scan, b, "--", "look"], ["look", scan, b]),
    ):
        (home / "calls").write_text("")
        with Terminal([binary, *args], codex.env, columns=100, rows=34) as t:
            t.until(lambda s: codex.calls("turn/start"))
            done(codex, t, "new1")
            leave(t)
        turns = codex.calls("turn/start")
        assert [[x.get("text") or x.get("path") for x in turn["input"]] for turn in turns] == [sent], (args, turns)
        (home / "say").unlink()


cases = [
    (exact_words, "a reserved word is a whole word, and a file name may have a comma"),
    (selectors, "a named session and --last exclude each other"),
    (own_provider, "a branch stays with the provider in use, and lists hold them all"),
    (unconfirmed, "the first prompt waits for a session that was confirmed"),
    (list_everywhere, "--all lists every folder"),
    (side_list_fails, "nothing is deleted without the list of side chats"),
    (no_successor, "a deleted conversation without a successor is no dead end"),
    (next_mode, "a mode chosen while the next conversation opens is used there"),
    (access_first, "a review or a goal waits for the access chosen for it"),
    (odd_names, "a name never acts as an instruction"),
    (first_name, "the first message names a thread, and Sessions keeps its order"),
    (workspace_routing, "workspace routing leaves Sessions and Fast mode in place"),
    (own_account, "lists hold the current account's sessions"),
    (real_folders, "folders are compared on disk"),
    (checked_move, "a folder change is checked before the original goes"),
    (first_trust, "a saved session opens in a folder only after a decision about it"),
    (launch_trust, "the first conversation needs a decision about its folder"),
    (checked_fork, "a branch is checked before it is used"),
    (blank_move, "a new conversation moves without gaining access"),
    (untrusted_source, "no worktree from an untrusted folder"),
    (used_worktree, "a worktree in use under another name stays"),
    (closing, "a closing conversation is read-only until Codex answers"),
    (failed_open, "a message to a conversation that never opened is kept once"),
    (plan_first, "the saved plan and mode come before the first message"),
]


if __name__ == "__main__":
    failed = False
    for run, name in cases:
        if sys.argv[2:] and run.__name__ not in sys.argv[2:]:
            continue
        with tempfile.TemporaryDirectory() as folder:
            try:
                run(str(Path(sys.argv[1]).resolve()), Path(folder))
                print(f"PASS  {name}")
            except BaseException:  # noqa: BLE001 - every failure is printed
                failed = True
                print(f"FAIL  {name}")
                traceback.print_exc()
    sys.exit(failed)

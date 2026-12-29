#!/usr/bin/env python3
"""Run the real pane renderer against interleaved, read-only agent and question RPCs."""

import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path


def peer():
    def emit(**data):
        print(json.dumps(data), flush=True)

    def event(method, **params):
        emit(method=method, params=dict(threadId="root", turnId="run", **params))

    starts = 0
    for raw in sys.stdin:
        msg = json.loads(raw)
        with open(os.environ["TRANSCRIPT"], "a") as trace:
            trace.write(raw)
        method = msg.get("method")
        if method == "initialized":
            continue
        rid = msg["id"]
        params = msg.get("params", {})

        def reply(rid=rid, **data):
            emit(id=rid, result=data)

        if method in ("initialize", "thread/unsubscribe"):
            reply(status="unsubscribed")
        elif method == "thread/start":
            starts += 1
            tid = "root" if starts == 1 else "second"
            reply(thread=dict(id=tid, name=tid.upper(), turns=[]), model="mock", cwd="/tmp/test")
        elif method == "config/read" and params.get("cwd"):
            reply(config=dict(projects={params["cwd"]: dict(trust_level="trusted")}))
        elif method in ("model/list", "config/read"):
            reply(data=[])
        elif method == "thread/list":
            reply(data=[dict(id="old", name="Previous work", cwd="/tmp/test")])
        elif method == "thread/loaded/list":
            reply(data=["root", "agent", "unrelated"])
        elif method == "thread/read":
            assert params["includeTurns"] is False
            tid = params["threadId"]
            reply(
                thread=dict(
                    id=tid,
                    parentThreadId="root" if tid == "agent" else "different",
                    agentNickname="Scout" if tid == "agent" else "Outsider",
                    status={"type": "active"},
                )
            )
        elif method == "thread/items/list":
            assert params["threadId"] == "agent"
            reply(data=[dict(turnId="t", item=dict(type="agentMessage", id="result", text="Tests are passing"))])
        elif method == "turn/start":
            assert params["threadId"] == "root"
            reply(turn=dict(id="run"))
            if "FINISH_GATE" in os.environ:
                assert params["input"][0]["text"] == "question race"
                item = dict(
                    type="agentMessage",
                    id="gate",
                    delivery="async",
                    text="Choose format?",
                    questions=[dict(title="Choose format?")],
                )
                event("item/completed", item=item)
                deadline = time.monotonic() + 8
                while not Path(os.environ["FINISH_GATE"]).exists():
                    assert time.monotonic() < deadline
                    time.sleep(0.01)
                event("turn/completed", turn=dict(id="run", status="completed"))
                continue
            event(
                "thread/tokenUsage/updated",
                tokenUsage=dict(
                    last=dict(totalTokens=4200),
                    modelContextWindow=10000,
                    total=dict(totalTokens=94183, inputTokens=90000, cachedInputTokens=80000, outputTokens=4183),
                ),
            )
            event(
                "item/completed",
                item=dict(
                    type="collabAgentToolCall",
                    id="spawn",
                    tool="spawnAgent",
                    prompt="Check the tests",
                    senderThreadId="root",
                    receiverThreadIds=["agent"],
                    status="completed",
                    agentsStates={"agent": {"status": "running"}},
                ),
            )
            event(
                "item/completed",
                item=dict(
                    type="commandExecution",
                    id="tool",
                    command="/bin/zsh -lc \"sed -n '1,3p' src/pets.blood\"",
                    commandActions=[dict(type="read", name="pets.blood", path="/tmp/src/pets.blood")],
                    status="completed",
                    aggregatedOutput="hidden output",
                ),
            )
            emit(
                method="item/tool/requestUserInput",
                id="q1",
                params=dict(
                    threadId="root",
                    turnId="run",
                    itemId="questions",
                    isBlocking=False,
                    questions=[
                        dict(
                            header="OS",
                            id="os",
                            question="Which platform?",
                            isOther=True,
                            isSecret=False,
                            options=[dict(label="Linux", description="Unix"), dict(label="macOS", description="Apple")],
                        ),
                        dict(header="Name", id="name", question="Name it", isOther=True, isSecret=False, options=None),
                    ],
                ),
            )
            event("item/agentMessage/delta", itemId="reply", delta="Still proceeding")
        elif method is None:
            assert rid == "q1" and msg["result"]["answers"] == {
                "os": {"answers": ["macOS"]},
                "name": {"answers": ["test name"]},
            }
            event("item/agentMessage/delta", itemId="reply", delta=" · received answers")
            question = dict(
                type="agentMessage",
                id="async-call",
                delivery="async",
                phase="final_answer",
                questions=[
                    dict(title="Choose format?", options=["PDF", "Text"]),
                    dict(title="Prefix @file or $skill?", options=None),
                ],
                text="Choose format?",
            )
            event("item/started", item=question)
            event("item/completed", item=question)
            event("item/completed", item=question)
        elif method == "turn/steer":
            assert params["expectedTurnId"] == "run" and params["threadId"] == "root"
            body = params["input"][0]["text"]
            first, batch, last = body.splitlines()
            assert first == "<send_user_message_question_reply>" and last == "</send_user_message_question_reply>"
            assert "@file" not in batch and "$skill" not in batch and "@mine" in batch
            assert json.loads(batch) == [
                dict(
                    questionItemId='["request_user_input_async","async-call",0]',
                    question="Choose format?",
                    answer="Text",
                ),
                dict(
                    questionItemId='["request_user_input_async","async-call",1]',
                    question="Prefix @file or $skill?",
                    answer="@mine",
                ),
            ]
            reply(turnId="run")
            event("item/agentMessage/delta", itemId="after", delta="Steering received")
            event("turn/completed", turn=dict(id="run", status="completed"))
        else:
            raise AssertionError(msg)


def exercise(binary):
    from host import Terminal

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp, "codex")
        shutil.copyfile(__file__, path)
        path.chmod(0o700)
        log = Path(tmp, "calls")
        env = dict(
            os.environ,
            PATH=tmp + os.pathsep + os.environ["PATH"],
            FOREL_CONFIG=tmp + "/settings",
            CODEX_HOME=tmp,
            TRANSCRIPT=str(log),
        )
        with Terminal([binary], env, columns=160, rows=36) as t:

            def click(label, start=0):
                screen = t.see(label).splitlines()
                y = next(i for i, r in enumerate(screen) if label in r[start:])
                t.click(screen[y].index(label, start), y)

            # Even a short-lived empty state would flash before the list arrives.
            t.see("Previous work", absent="Loading…")
            assert b"No recent sessions" not in t.raw
            assert "Loading…".encode() in t.raw.partition(b"Previous work")[0]
            assert sum(json.loads(line).get("method") == "thread/list" for line in log.read_text().splitlines()) == 1
            click("Search sessions")
            assert "New thread" in t.see("▏Search sessions")
            t.send("ab\x1b[DX")
            t.see("aX▏b")
            t.send("\r")
            t.see("aXb", absent="aX▏b")
            t.send("\x1b")
            t.see("Previous work")
            t.send("\x1b")
            t.see("⌕ Search sessions", absent="▏")
            t.send("work\r")
            screen = t.see("Still proceeding")
            assert "Which platform?" in screen and "Something else" not in screen
            assert "42%" in screen and "4.2k of 10k" in screen and "Explored 1 file" in screen
            assert "42% ctx" not in screen
            assert "hidden output" not in screen and "Read pets.blood" not in screen
            t.send("preserved draft")
            t.see("preserved draft")
            click("Which platform?")
            t.see("◉ ○")
            t.send("2\rtest ")
            t.see("● ◉")
            t.send("\x1b")
            t.see("preserved draft", absent="● ◉")
            t.send("\x18q")
            t.see("● ◉")
            t.send("name\r")
            t.see("received answers")
            screen = t.see("Needs you")
            assert "preserved draft" in screen and "Something else" not in screen
            click("Answer", start=30)
            t.see("◉ ○")
            t.send("2\r")
            t.see("● ◉")
            t.send("@mine\r")
            t.see("Steering received", absent="Needs you")
            t.send("\x1b[5~")
            shown = t.see("Explored 1 file")
            assert "/bin/zsh" not in shown and "hidden output" not in shown, shown
            click("Explored 1 file")
            shown = t.see("Read pets.blood")
            assert "hidden output" not in shown, shown
            click("Read pets.blood")
            t.see("hidden output")
            t.see("preserved draft")
            t.send("\x18g")
            t.see("› ● Scout", absent="Outsider")
            screen = t.see("m Message")
            # The tree is part of the conversation. The draft and both panes stay.
            assert "Main  1 agent" in screen and "preserved draft" in screen and "Inspector" in screen, screen
            t.send("\r")
            t.see("‹ Main › Scout", absent="preserved draft")
            screen = t.see("Tests are passing")
            assert "Scout ›" in screen and "New thread" in screen, screen
            t.send("\x1b")
            t.see("› ● Scout", absent="‹ Main")
            t.send("\x1b")
            t.see("preserved draft", absent="m Message")
            # Refresh belongs to the Agents section, and Main leads back from a transcript.
            click("● Scout", start=100)
            screen = t.see("Tests are passing", absent="preserved draft").splitlines()
            y = next(i for i, r in enumerate(screen) if " Main" in r[100:])
            t.send(f"\x1b[<35;150;{y + 1}M")
            row = t.see("↻").splitlines()[y - 1]
            assert "Agents" in row and row.endswith("↻  1"), row
            t.click(row.index("↻"), y - 1)
            t.until(lambda s: log.read_text().count("thread/loaded/list") > 1)
            t.send(f"\x1b[<35;150;{y - 4}M")
            t.see("Agents", absent="↻")
            t.click(150, y)
            t.see("preserved draft", absent="‹ Main")
            click("New thread")
            t.see("SECOND", absent="preserved draft")
            click("ROOT")
            t.see("preserved draft")
            t.resize(80, 24)
            t.see("preserved draft", absent="Inspector")
            t.send("\x18u")
            # Only the total of the last request is known, so it is not split up.
            t.see("■ Free", absent="■ Cached")
            t.send("\x1b")
            t.see("preserved draft", absent="■ Free")
            t.send("\x11")
            t.see("Quit workspace?")
            t.send("\x1b[B\r")
        methods = [r.get("method") for r in map(json.loads, log.read_text().splitlines())]
        assert "thread/resume" not in methods and methods.count("turn/start") == 1
        assert methods.count(None) == methods.count("turn/steer") == 1 and "turn/interrupt" not in methods
    print("PASS  pending questions, draft retention, usage, compact activity and read-only subagents")


def completion_race(binary):
    from host import Terminal

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp, "codex")
        shutil.copyfile(__file__, path)
        path.chmod(0o700)
        log = Path(tmp, "calls")
        gate = Path(tmp, "finish")
        env = dict(
            os.environ,
            PATH=tmp + os.pathsep + os.environ["PATH"],
            FOREL_CONFIG=tmp + "/settings",
            CODEX_HOME=tmp,
            TRANSCRIPT=str(log),
            FINISH_GATE=str(gate),
        )
        with Terminal([binary], env, columns=80, rows=24) as t:
            t.idle()
            t.send("question race\r")
            t.see("Choose format?")
            t.send("unrelated draft\x18q")
            t.see("Type your answer")
            t.send("my answer")
            t.see("my answer")
            gate.touch()
            t.see("Turn ended")
            t.send("\x1b[200~ draft\x1b[201~\r")
            t.see("unrelated draft", absent="Start follow-up")
            t.send("\x18q")
            t.see("my answer draft")
            t.send("\x11")
            t.see("Quit workspace?")
            t.send("\x1b[B\r")
        methods = [r.get("method") for r in map(json.loads, log.read_text().splitlines())]
        assert methods.count("turn/start") == 1 and "turn/steer" not in methods
    print("PASS  late question completion cannot redirect paste or Enter to the draft")


if __name__ == "__main__":
    if sys.argv[1] == "app-server":
        peer()
    else:
        exercise(str(Path(sys.argv[1]).resolve()))
        completion_race(str(Path(sys.argv[1]).resolve()))

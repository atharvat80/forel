#!/usr/bin/env python3
"""The usage page against a scripted Codex and a scripted OpenAI backend."""

import json
import os
import sys
import tempfile
import time
import traceback
from base64 import urlsafe_b64encode
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

HOST = "https://chatgpt.com/backend-api/wham/"


def curl():
    """Stands in for curl, so no test can reach the network."""
    home = Path(os.environ["PEER"])
    config = sys.stdin.read()
    with open(home / "sent", "a") as f:
        f.write(json.dumps(dict(argv=sys.argv[1:], config=config)) + "\n")
    url = next(x for x in config.splitlines() if x.startswith("url = "))[7:-1]
    token = config.split("Bearer ")[1].split('"')[0]
    for rule in json.loads((home / "backend").read_text()):
        if rule["path"] in url and rule.get("token", token) == token:
            time.sleep(rule.get("wait", 0))
            print(json.dumps(rule.get("body")) + f"\n{rule['status']}", end="")
            return
    print("\n404", end="")


def token(account, serial="first"):
    claims = {"https://api.openai.com/auth": dict(chatgpt_account_id=account, chatgpt_user_id="u"), "n": serial}
    return f"head.{urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip('=')}.sign"


def day():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


NEXT, END = "\x1b[C", "\x1b[F"


def signed_in(account, plan, serial="first"):
    return {
        "account/read": dict(account=dict(type="chatgpt", planType=plan)),
        "account/usage/read": dict(
            summary=dict(lifetimeTokens=7654321, peakDailyTokens=4321),
            dailyUsageBuckets=[dict(startDate=day(), tokens=4321)],
            threadUsage=dict(
                threadId="main",
                estimatedUsageCreditsMicros=2500000,
                groups=[dict(model="fixture", estimatedUsageCreditsMicros=2500000, totalTokens=5000)],
            ),
        ),
        "account/rateLimits/read": dict(
            accountId=account,
            rateLimits=dict(limitId="codex", primary=dict(usedPercent=81, windowDurationMins=300), secondary=None),
        ),
        "getAuthStatus": dict(authMethod="chatgpt", authToken=token(account, serial)),
        "thread/list": dict(
            data=[dict(id="main", name="Fix the parser", cwd="/tmp", updatedAt=int(time.time()))], nextCursor=None
        ),
    }


def peer(home, **rules):
    from parity import TALK, Codex, stay_there

    stay_there(home)

    codex = Codex(
        home,
        threads=dict(main=dict(turns=TALK)),
        usage=dict(
            total=dict(totalTokens=5000, inputTokens=4000, outputTokens=1000),
            last=dict(totalTokens=5000),
            modelContextWindow=20000,
        ),
        **rules,
    )
    (home / "curl").write_text(f"#!{sys.executable}\nexec(compile(open({__file__!r}).read(), 'curl', 'exec'))\n")
    (home / "curl").chmod(0o700)
    (home / "sent").touch()
    return codex


def answers(home, *rules):
    (home / "next-backend").write_text(json.dumps(rules))
    (home / "next-backend").rename(home / "backend")


def sent(home):
    return [json.loads(x) for x in (home / "sent").read_text().splitlines()]


def ok(path, body, **more):
    return dict(path=path, status=200, body=body, **more)


def tokens(n):
    group = dict(dimensions=dict(model="gpt-x"), uncached_text_input_tokens=n, text_output_tokens=1)
    return dict(data=[dict(date=day(), groups=[group])])


def workspace_plan(binary, home):
    from host import Terminal
    from parity import TALK

    codex = peer(home, results=signed_in("acme", "business"))
    answers(
        home,
        ok("profiles/me", dict(stats=dict(total_threads=33))),
        dict(path="token-usage", status=500, body="PRIVATE DETAIL"),
        ok("thread_usage/query", dict(threads=[dict(thread_id="main", estimated_usage_credits_micros=1750000)])),
    )
    with Terminal([binary, "resume", "main"], codex.env, columns=100, rows=40) as t:
        t.see("Reply to Third")
        t.idle()
        assert not codex.calls("account/usage/read") and not codex.calls("getAuthStatus")
        t.send("/usage\r")
        t.see("Tokens in this thread")
        s = t.see("2.50 credits")
        assert "Cache writes" in s and "—" in s, s
        s = t.see("Business plan")
        assert "81%" in s, s
        assert {json.dumps(x) for x in codex.calls("account/usage/read")} == {"{}", '{"threadId": "main"}'}
        # The rest is on the same page, further down.
        t.send(NEXT)
        t.send(NEXT)
        # It is still loading, and the section stays at the top as it grows.
        s = t.until(lambda s: "33" in s and "Tokens in this thread" not in s)
        assert "7.7M" in s and "How you use Codex" in s, s
        t.see("Could not load this.  r Retry")
        assert "PRIVATE" not in t.raw.decode(errors="replace")
        t.until(lambda s: any("thread_usage" in x["config"] for x in sent(home)))
        order = ["profiles/me", "user-token-usage", "user-credit-usage", "daily-plugin", "daily-skill", "thread_usage"]
        found = [next(i for i, x in enumerate(sent(home)) if part in x["config"]) for part in order]
        assert found == sorted(found), "the reports did not load from the top"
        # A report on its way is not asked for again, so the first answer has to
        # be on the page before the next one is put in its place.
        t.until(lambda s: "1.75" in s or t.send(END))
        answers(home, ok("token-usage", tokens(1234)), ok("thread_usage/query", dict(threads=[])))
        t.send("r")
        t.see("1.2k in 30 days")
        t.see("gpt-x")
        # The page grows below while the last reports arrive.
        t.until(lambda s: "Chat usage unavailable" in s or t.send(END))
        asked = [x for x in sent(home) if "token-usage" in x["config"]]
        t.send("\x1b")
        t.see("Reply to Third")
        t.send("/usage\r")
        t.see("Tokens in this thread")
        t.send(NEXT * 3)
        t.see("1.2k in 30 days")
        assert asked == [x for x in sent(home) if "token-usage" in x["config"]], "a report was read twice"
        # The login changes elsewhere. Nothing of the old account may stay.
        codex.rules(threads=dict(main=dict(turns=TALK)), results=signed_in("home", "plus"))
        answers(home, ok("profiles/me", dict(stats=dict(total_threads=2))))
        codex.say("account/updated", authMode="chatgpt", planType="plus")
        t.see("No earlier limits to show yet.")
        s = t.see("Usage by")
        assert "Tokens by" not in s and "gpt-x" not in s, s
        t.send("\x1b")
        t.see("Reply to Third")
        t.send("\x11")
    for one in sent(home):
        assert one["argv"] == ["-q", "-K", "-"], "the token must not be an argument"
        assert one["config"].startswith(f'url = "{HOST}') and 'proto = "=https"' in one["config"]
        assert "location" not in one["config"]
    kept = [p for p in home.rglob("*") if p.is_file() and p.name not in ("rules", "sent", "curl", "codex")]
    for path in kept:
        assert token("acme") not in path.read_text(errors="replace"), f"{path} holds the token"


def expired_token(binary, home):
    from host import Terminal

    codex = peer(home, results=signed_in("acme", "team"))
    fresh = token("acme", "second")
    answers(
        home,
        ok(
            "daily-skill",
            dict(data=[dict(date=day(), skill_usage_overviews=[dict(display_name="pdf", invocation_counts=6)])]),
            token=fresh,
        ),
        ok("profiles/me", dict(stats=dict(total_threads=4)), token=fresh),
        dict(path="", status=401),
    )
    with Terminal([binary, "resume", "main"], codex.env, columns=100, rows=30) as t:
        t.see("Reply to Third")
        t.idle()
        t.send("/usage\r")
        t.see("Tokens in this thread")
        t.send(END)
        # Said once for all the reports, after one try with a new token.
        s = t.see("Sign in again to see this.  r Retry")
        assert "Reports by OpenAI" in s and s.count("r Retry") == 1, s
        asked = codex.calls("getAuthStatus")
        assert [x["refreshToken"] for x in asked] == [False, True], asked
        from parity import TALK

        codex.rules(threads=dict(main=dict(turns=TALK)), results=signed_in("acme", "team", "second"))
        t.send("r")
        t.send(END)
        t.see("6 in 30 days")
        t.see("pdf")
        t.send("\x1b")
        t.idle()
        t.send("\x11")


def no_account(binary, home):
    from host import Terminal

    results = {"account/read": dict(account=dict(type="apiKey"))}
    failed = {"account/usage/read": dict(code=-32600, message="chatgpt authentication required")}
    codex = peer(home, results=results, errors=dict(failed, **{"account/rateLimits/read": dict(code=-1, message="NO")}))
    with Terminal([binary, "resume", "main"], codex.env, columns=80, rows=24) as t:
        t.see("Reply to Third")
        t.idle()
        t.send("\x18u")
        s = t.see("Tokens in this thread")
        assert "Estimated" not in s, s
        t.send("/")
        t.send(END)
        s = t.see("This sign-in has no account usage")
        assert "Tokens by" not in s and "Reports by" not in s, s
        t.send("q")
        s = t.see("Reply to Third")
        # A failed read is the page's own business, not a notice in the chat.
        assert "authentication required" not in s and "NO" not in s, s
        assert not codex.calls("getAuthStatus") and not sent(home)
        t.send("\x11")


def slow_answer(binary, home):
    from host import Terminal

    codex = peer(home, results=signed_in("acme", "business"))
    answers(home, ok("token-usage", tokens(5), wait=30), ok("daily-plugin", dict(data=[])))
    with Terminal([binary, "resume", "main"], codex.env, columns=180, rows=40) as t:
        t.see("Reply to Third")
        t.idle()
        t.send("/usage weekly\r")
        s = t.see("Weekly activity")
        # A wide window keeps the conversation next to it.
        assert "Reply to Third" in s, s
        t.see("Loading…")
        # One report at a time, so the slow one holds back those below it.
        t.until(lambda s: any("token-usage" in x["config"] for x in sent(home)))
        assert not any("daily-plugin" in x["config"] for x in sent(home))
        t.send("\t")
        t.send("still typing")
        t.see("still typing")
        t.send("\x15")
        begun = time.monotonic()
        t.send("\x11")
        t.until(lambda s: t.process.poll() is not None or "Quit" in s)
        if t.process.poll() is None:
            t.send("\x1b[B\r")
            t.until(lambda s: t.process.poll() is not None)
        assert time.monotonic() - begun < 5, "a request kept the app open"


TESTS = [workspace_plan, expired_token, no_account, slow_answer]


def run(binary, test):
    with tempfile.TemporaryDirectory() as home:
        try:
            test(binary, Path(home).resolve())
            return f"PASS  usage: {test.__name__.replace('_', ' ')}", True
        except BaseException:  # noqa: BLE001 - every failure is printed
            return f"FAIL  {test.__name__}\n{traceback.format_exc()}", False


if __name__ == "__main__":
    if sys.argv[1] == "-q":
        curl()
        sys.exit()
    binary = str(Path(sys.argv[1]).resolve())
    chosen = [f for f in TESTS if len(sys.argv) < 3 or f.__name__ in sys.argv[2:]]
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda f: run(binary, f), chosen))
    for text, _ in results:
        print(text)
    sys.exit(not all(ok for _, ok in results))

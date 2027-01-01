"""Check async and blocking Plan input through Codex with a local Responses stream."""

import http.server
import json
import os
import sys
import tempfile
import threading
from pathlib import Path

from host import Terminal


class Mock(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        if not self.path.endswith("/responses"):
            self.send_error(404)
            return
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        calls.append(request)
        index = len(calls)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()

        def event(kind, **fields):
            self.wfile.write(b"data: " + json.dumps(dict(type=kind, **fields)).encode() + b"\n\n")
            self.wfile.flush()

        event("response.created", response={"id": f"r{index}"})
        if index == 1:
            args = dict(questions=[dict(title="Which format?", options=["CSV", "JSON"])])
            item = dict(
                type="function_call",
                name="request_user_input_async",
                id="fc_one",
                call_id="ask-one",
                arguments=json.dumps(args),
            )
            if any(tool.get("name") == "message_user" for tool in request.get("tools", [])):
                item["namespace"] = "message_user"
        elif index == 4:
            args = dict(
                questions=[
                    dict(
                        id="pets",
                        header="Pet library",
                        question="Which pets should we include?",
                        options=[
                            dict(label="Custom pets", description="Import from a local file."),
                            dict(label="Eight built-ins", description="Draw all eight using terminal text."),
                        ],
                    )
                ]
            )
            item = dict(
                type="function_call",
                name="request_user_input",
                id="fc_plan",
                call_id="ask-plan",
                arguments=json.dumps(args),
            )
        else:
            if index == 2:
                working.set()
                release.wait(20)
            item = dict(
                type="message",
                role="assistant",
                id=f"m{index}",
                content=[
                    dict(
                        type="output_text",
                        text={2: "Still working", 3: "Answer received"}.get(index, "Plan choice received"),
                    )
                ],
            )
        event("response.output_item.done", item=item)
        event("response.completed", response={"id": f"r{index}", "status": "completed", "output": []})


calls = []
working, release = threading.Event(), threading.Event()
binary = str(Path(sys.argv[1]).resolve())
with tempfile.TemporaryDirectory() as tmp, http.server.ThreadingHTTPServer(("127.0.0.1", 0), Mock) as server:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        os.chdir(tmp)
        Path("config.toml").write_text(
            'model="gpt-6-astra"\nmodel_provider="fixture"\n'
            '[model_providers.fixture]\nname="Test provider"\nwire_api="responses"\n'
            f'base_url="http://127.0.0.1:{server.server_port}/v1"\n'
        )
        env = dict(os.environ, HOME=tmp, CODEX_HOME=tmp, FOREL_CONFIG=tmp + "/prefs.json")
        for k in ["OPENAI_API_KEY", "CODEX_API_KEY", "OPENAI_BASE_URL", "CODEX_APP_SERVER_URL"]:
            env.pop(k, None)
        with Terminal([binary], env, columns=152, rows=32) as t:
            t.idle(timeout=12)
            t.send("Begin work\r")
            assert working.wait(10)
            assert "accepted" in json.dumps(calls[1]["input"][-2:]), str(calls[1]["input"][-1])[:350]
            t.see("1 question", absent="Something else")
            t.send("unrelated draft")
            t.send("\x18q")
            t.see("Something else")
            t.send("2\r")
            t.see("→  JSON")
            release.set()
            t.see("Answer received", timeout=12)
            t.see("unrelated draft", absent="1 question")
            assert len(calls) == 3
            incoming = [
                p["text"]
                for msg in calls[2]["input"]
                if msg.get("role") == "user"
                for p in msg["content"]
                if p.get("type") == "input_text"
            ]
            (answer,) = [text for text in incoming if "<send_user_message_question_reply>" in text]
            assert "unrelated draft" not in answer
            assert json.loads(answer.splitlines()[1]) == [
                dict(question="Which format?", answer="JSON", questionItemId='["request_user_input_async","ask-one",0]')
            ]
            # Start a new turn for the plan after the answer finishes.
            t.see("↵ Send", absent="↵ Send now")
            t.send("\x03/plan Choose the pets\r")
            t.see("Which pets should we include?", timeout=10)
            t.answer("2")
            t.see("› 2  Eight built-ins")
            t.send("\r")
            screen = t.see("Plan choice received", timeout=10)
            assert "? Pet library  →  Eight built-ins" in screen, screen
            assert len(calls) == 5
            (output,) = [
                msg["output"]
                for msg in calls[4]["input"]
                if msg.get("type") == "function_call_output" and msg.get("call_id") == "ask-plan"
            ]
            assert json.loads(output)["answers"]["pets"]["answers"] == ["Eight built-ins"], output
            t.idle()
            t.send("\x11")
        (record,) = Path(tmp).glob("prefs.json.plan-*")
        thread_id = record.name.removeprefix("prefs.json.plan-")
        with Terminal([binary, "resume", thread_id], env, columns=152, rows=42) as t:
            screen = t.see("Plan choice received", timeout=12, absent="Something else")
            assert screen.count("Which format?") == 1 and "→  JSON" in screen, screen
            assert screen.count("Pet library") == 1, screen
            assert screen.index("Pet library  →  Eight built-ins") < screen.index("Plan choice received"), screen
            assert len(calls) == 5
            t.send("\x11")
        print("PASS  real Codex async questions, prompt isolation, Plan option labels and replay")
    finally:
        release.set()
        server.shutdown()

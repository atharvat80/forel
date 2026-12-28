"""A live Codex app-server handshake in a disposable home. No model turn."""

import os
import sys
import tempfile
from pathlib import Path

from host import Terminal

with tempfile.TemporaryDirectory() as tmp:
    # Reserved local ports keep this independent of any inference service.
    (Path(tmp) / "config.toml").write_text(
        '[model_providers.openrouter]\nname="OpenRouter"\nbase_url="http://127.0.0.1:1/v1"\nwire_api="responses"\n'
        '[model_providers.local]\nname="Local"\nbase_url="http://127.0.0.1:2/v1"\nwire_api="responses"\n'
    )
    env = dict(os.environ, CODEX_HOME=tmp, FOREL_CONFIG=tmp + "/preferences.json")
    with Terminal([sys.argv[1]], env, columns=108, rows=26) as t:
        t.idle(timeout=15)
        t.send("/approval\r")
        screen = t.see("Approve for me", timeout=12)
        assert "Ask for approval" in screen
        t.send("\x1b")
        t.idle(absent="Who approves")
        t.send("/provider\r")
        t.see("OpenRouter")
        t.see("Local")
        t.send("\x1b")
        t.idle(absent="New thread with provider")
        t.send("/plugins\r")
        t.see("No plugins", timeout=12)
        t.send("\x1b")
        t.idle(absent="No plugins")
        t.send("/mcp\r")
        t.see("No MCP servers", timeout=12)
        t.send("\x1b")
        t.idle(absent="No MCP servers")
        t.send("/settings\r")
        t.see("Theme")
        t.send("\x11")
    print("PASS  local Codex app-server initialized and opened a thread")

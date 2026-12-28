"""Check coverage against the user's local Codex tag without network access."""

import json
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CODEX = Path(os.environ.get("CODEX_SOURCE", ROOT / ".cache/codex"))
TAG = "rust-v0.180.0"


def stock_commands():
    source = subprocess.check_output(
        ["git", "-C", CODEX, "show", f"{TAG}:codex-rs/tui/src/slash_command.rs"], text=True
    )
    source = source.split("pub enum SlashCommand {", 1)[1].split("\n}", 1)[0]
    names = set()
    alias = None
    for line in source.splitlines():
        label = re.search(r'(?:to_string|serialize) = "([^"]+)"', line)
        if label:
            alias = label.group(1)
        entry = re.fullmatch(r"\s*(\w+),", line)
        if entry:
            names.add(alias or re.sub(r"(?<!^)(?=[A-Z])", "-", entry.group(1)).lower())
            alias = None
    return names


def require(holds, message):
    """An assertion that `python -O` keeps."""
    if not holds:
        raise SystemExit(f"Audit failed: {message}")


def describe(binary):
    """What the built program says it offers, not what its source looks like."""
    return json.loads(subprocess.check_output([binary, "--describe"], text=True, timeout=5))


def check_catalog(catalog):
    # packages/workspace/catalog_tests.blood runs each of these commands.
    labels = [c["name"] for c in catalog["commands"]]
    names = set(labels)
    require(names and len(names) == len(labels), "missing or duplicate catalog entries")
    pairs = [(c["alias"], c["name"]) for c in catalog["commands"] if c["alias"]]
    aliases = dict(pairs)
    require(len(aliases) == len(pairs), "an alias has two commands")
    require(not names.intersection(aliases), "an alias has its own row")
    keys = catalog["preferences"]
    require(keys and len(set(keys)) == len(keys), "missing or duplicate preference key")
    return names, aliases


def check_terminal(names, aliases, quiet, handoff, private):
    def screen(keys):
        return subprocess.check_output([ROOT / ".build/forel", "--snapshot", "108", "26", keys], text=True, timeout=5)

    # The footer names the mode.
    def planning(frame):
        return bool(re.search(r"(^|   )  ?Plan  ", frame.rstrip().splitlines()[-1]))

    # Run the real input decoder and renderer against the offline fixture.
    palette = "\x10"
    # A full list leaves out the quiet commands, which a search still finds.
    shown = len(names - quiet)
    require(quiet < names and "code" not in quiet, f"unexpected quiet commands: {sorted(quiet)}")
    require(f"Commands    1 / {shown - 1} " in screen(palette), "the palette misses a command")
    require(f"Commands    1 / {shown} " in screen("/plan\r" + palette), "the palette misses /code in Plan mode")
    require("/code " not in screen(palette + "code"), "/code is offered outside Plan mode")
    for token in sorted(names.union(aliases)):
        label = aliases.get(token, token)
        for prefix in ("/", palette, palette + "/"):
            context = "/plan\r" if label == "code" else ""
            require(f"› /{label} " in screen(context + prefix + token), f"wrong result for {prefix + token!r}")
    for label in sorted(names):
        require("Unknown command" not in screen(f"/{label}\r"), f"/{label} does nothing")

    # A space ends the suggestions, so Enter takes the word as it stands.
    for token, answer, end in [(t, "only in stock Codex", "\r") for t in sorted(handoff)] + [
        (t, "Unknown command", " \r") for t in sorted(private)
    ]:
        frame = screen(f"/plan\r/{token}{end}")
        kept = re.search(rf"› /{re.escape(token)}\s", frame)
        require(planning(frame) and answer in frame and kept, f"/{token} is not refused as {answer!r}")

    inserted = "first draft" + palette + "plan\t"
    for keys, shown in [
        (palette + "/diff\r", "Working tree"),
        (palette + "dff\r", "Working tree"),
        ("/diff turn\r", "Turn diff"),
        ("/sidebar keep this text\r", "/sidebar keep this text"),
        (inserted, "/plan first draft"),
        (inserted + "\x1a", "› first draft"),
        # A name has its own dialog and never takes the draft.
        ("first draft" + palette + "rename\t", "Rename thread"),
        ("first draft" + palette + "init\r", "› first draft"),
    ]:
        require(shown in screen(keys), f"{keys!r} does not show {shown!r}")
    for keys, expected in [(palette + "pla\r", True), ("", False), ("/pla\r", True)]:
        require(planning(screen(keys)) == expected, f"{keys!r} leaves the wrong mode")


if __name__ == "__main__":
    stock = stock_commands()
    catalog = describe(ROOT / ".build/forel")
    names, aliases = check_catalog(catalog)
    public = names.union(aliases)

    checklist = (ROOT / "docs/parity/commands.md").read_text()
    native, stock_only = checklist.split("## Stock Codex handoff", 1)
    documented = set(re.findall(r"`/([a-z-]+)`", native))
    handoff = set(re.findall(r"`/([a-z-]+)`", stock_only)) - {"codex"}
    missing = (public - documented) | (stock - documented - handoff)
    require(not missing, f"missing from the workflow checklist: {sorted(missing)}")
    listed = set(catalog["stock_only"])
    require(
        handoff == listed == stock - public,
        f"stock-only list: {sorted((handoff ^ listed) | (listed ^ (stock - public)))}",
    )
    private = {"edit", "versions", "use-plan", "apply", "original", "palette", "sidebar", "tools"}
    unsupported = private | handoff
    require(not public & unsupported, f"unexpected public names: {sorted(public & unsupported)}")
    quiet = {c["name"] for c in catalog["commands"] if c["quiet"]}
    check_terminal(names, aliases, quiet, handoff, private)
    print(
        f"Checked {len(stock)} Codex command names, {len(names)} Forel commands, "
        f"{len(aliases)} aliases and {len(catalog['preferences'])} preferences."
    )
    print(f"Checked inline and palette search, draft recovery and {len(unsupported)} unsupported names.")

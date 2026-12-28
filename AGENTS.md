# Forel

Forel is a Blood terminal frontend for `codex app-server --stdio`.

- **Codex** handles authentication, providers, model capabilities and inference. It loads repository instructions, skills, plugins and MCP tools, runs agents and tools, and enforces sandbox and approval policies. It manages context, compaction, token usage, rate limits and persistent threads, including resume, fork and rollback.
- **Forel** handles terminal rendering, input, navigation, preferences, drafts and plan editing. It routes requests and events, displays thread and agent activity, and returns the user's approval decisions to Codex.

Before adding local logic, check the app-server API for an existing request, response field or notification. Reuse it through `packages/codex/` and treat server state as authoritative for Codex behavior.

## Keep exploration small

- Check `git status --short` and preserve concurrent edits. Start with the affected handler and the closest `*_tests.blood` case.
- Use `rg -n` in the relevant package, then `sed -n` for the matching function. Aim for 1–2k tokens per exploratory call. Narrow truncated searches by path or symbol. Use scoped diffs to revisit changes instead of rereading whole files.
- Search headings in `docs/guide.md` and `docs/architecture/workspace.md` first. For Codex, use `git -C .cache/codex grep <pattern> <tag> -- codex-rs/app-server-protocol/src` with `TAG` from `tools/audit.py`. Substitute `codex-rs/tui/src` for stock UI behavior. The checkout can be ahead of the installed CLI.
- When working in parallel, split by file ownership. Share paths, symbols and failing cases so others can skip the same searches. Run the integrated suite once after combining changes.

## Where to start

The event loop lives in `apps/forel/runtime.blood`. Within `packages/`, follow the relevant path.

- **RPC and state** — `codex/rpc.blood` sends turns, `codex/catalog.blood` correlates replies, `codex/events.blood` handles notifications. Preserve thread and turn filtering. Shared session types live in `core/session.blood`.
- **Commands** — update `commands/catalog.blood` including `SECTIONS`, check `commands/policy.blood` and dispatch in `workspace/actions.blood`. For public changes, update the repo's `docs/parity/commands.md` and run `make audit`.
- **UI** — start in `workspace/` with `input.blood`, `mouse.blood` or `layout.blood`. For Sessions and Inspector, see `panes.blood`, `pane_layout.blood` and `pane_input.blood`. Keep paint and hit targets together. Use `ui/` for cell widths, `transcript/` for rendering and `composer/` for editing.

## Fast feedback

- `make prepare` sets up the pinned toolchain and generated `pkg/`. Leave generated files alone. Follow nearby Blood examples for ownership, fallible calls and `needs`. Search the package for helper name collisions, including tests.
- Run `make check` for type errors. Filter native tests by title, e.g. `.build/toolchain/blood test packages/codex -k 'compaction inside'`. Verify the filter picked a test.
- For UI iteration, run `make dev` then `.build/forel-dev --snapshot 108 26`. Check a narrow or wide layout too. Review intended changes before `make snapshots` and inspect the fixture diff.
- For interaction tests, run `make build` after app changes, then the relevant script, e.g. `python3 tests/panes.py .build/forel`. Reuse the binary for Python-only changes.
- `make test` includes lint, checks, native and scripted terminal tests. Skip redundant full runs. Capture verbose logs in a temporary file, preserve the exit status and inspect the first failure.

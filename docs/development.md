# Development

[Build from source](../README.md#build-from-source) covers fetching the toolchain and building. This page covers what comes after. See also [architecture](architecture/workspace.md) and [measurement notes](decisions/performance.md).

## Iterating

- `make dev` builds `.build/forel-dev` for faster iteration.
- `make check` reports type errors.
- `make lint` checks the Blood code and the Python scripts, and fails on any finding.
- `make format` sorts imports and formats the Python. Blood has no formatter yet.

Lint and format run [Ruff](https://docs.astral.sh/ruff/) through [uv](https://docs.astral.sh/uv/), which downloads the pinned version once. Python 3 is used for testing.

## Tests

| Target | What it does |
| --- | --- |
| `make test` | Runs the linters, native tests and a scripted app-server in a pseudo-terminal. |
| `make test-live` | Uses a disposable Codex home and sends no inference request. |
| `make test-approvals` | Verifies that automatic review applies to the next command in the same task and expires before the next task. |
| `make test-review` | Review interruption. |
| `make test-side` | Concurrent side conversations. |
| `make test-questions` | Plan questions. |
| `make test-agents` | Subagent approvals. |
| `make test-parity`, `make test-turns` | Shell commands, rewind, goals and compaction. |
| `make test-appkit` | Checks native spelling and grammar. Needs access to macOS spelling services. |
| `make audit` | Checks the local Codex tag in `.cache/codex` or `CODEX_SOURCE`, a clone of [openai/codex](https://github.com/openai/codex) that has the tag `rust-v0.180.0`, runs command snapshots and exercises command behavior against a scripted server. |
| `make test-behavior` | Just the command behavior from `make audit`. |
| `make bench` | Measures process-level snapshots, tracked-file listing and replays of typing, panning, restoring and waiting inside the program. |

`make test-approvals` and the targets from `make test-review` to `make test-turns` use the installed Codex CLI and a local mock server.

## Snapshots

A plain-text snapshot is available with `.build/forel --snapshot 108 26`. [The default frame](../tests/snapshots/108x26.txt), [both panes](../tests/snapshots/140x24.txt), [palette](../tests/snapshots/108x26-palette.txt), [settings](../tests/snapshots/108x26-settings.txt), [plan review](../tests/snapshots/108x26-plan.txt), [comments](../tests/snapshots/108x26-feedback.txt) and [split diff](../tests/snapshots/108x26-split.txt) are also saved as test fixtures. `make snapshots` updates them.

## What an installation contains

`make shipped` lists the files, which all go in one folder: `forel`, `forel-finder`, `forel-words` and `forel-pets`, and on macOS also `forel-spell` and `forel-guard`. Without `forel-guard`, voice does not start on a Mac. `make install` copies them for you.

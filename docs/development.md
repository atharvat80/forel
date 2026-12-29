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

## The website

`site/` is a static page with no build step of its own. Its terminal is the real workspace: `apps/web` exports it to WebAssembly, `site/terminal.js` stands in for the terminal and `site/codex.js` for `codex app-server`, with scripted replies. A small model can answer what visitors write themselves, as described below. `site/blood.js` draws the blood. The steps of the tour are `STEPS` in `site/page.js`. They are one conversation, and each step starts a workspace of its own that has quickly played the ones before it.

- `make site` rebuilds `site/forel.wasm`. Run it after changing `apps/web` or `packages/`, and commit the result. It needs `wasm-ld`, from `brew install lld`. `BLOOD_WASM_LD` names another copy. With `wasm-opt`, from `brew install binaryen`, the file is a tenth smaller and draws faster. `WASM_OPT` names another copy.
- `site/spelling.js` checks writing on the page, where the Mac's checker is out of reach. Its words come from `site/words.txt`, which `python3 tools/site_words.py` writes from SCOWL and `packages/terminal/words`. Visitors only load them once they write something.
- `make serve-site` serves the page at `http://127.0.0.1:8000`. Opening the file directly does not work, because browsers don't load modules from disk. This server tells the browser to check for changes on every load.

A push to `main` that changes `site/` publishes it with `.github/workflows/pages.yml`, which puts the commit in place of `?v=dev` in the page's own links so that nobody gets old and new files together. The link to `forel.wasm` gets a hash of the file instead, so it is only downloaded again when it changed. In the repository's settings, set **Pages → Source** to **GitHub Actions** first. The sprite sheets in `site/pets` are half-size copies of `assets/pets`.

### Replies from a model

`worker/` is a Cloudflare Worker that passes visitors' own messages to a small open model on Workers AI. The tour, the buttons, approvals and diffs stay scripted, and so does everything else while `REPLIES` in `site/codex.js` is empty. To turn it on:

1. In `worker/`, run `wrangler login` and then `wrangler deploy`. It needs a free Cloudflare account. `bunx wrangler` or `npx wrangler` runs it without installing.
2. Put the address that it prints in `REPLIES`. The page then says that messages go to a model on Cloudflare.

`worker/wrangler.toml` has the model, the pages that may ask and how often one visitor can. The free plan has a daily allowance. Once it is used up, or when the Worker can't be reached, the scripted replies take over. An account on the paid plan is charged for what goes over the allowance instead.

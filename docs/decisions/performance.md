# Measuring the frontend

Use `make bench` for two repeatable checks. It prints the compiler the build used. Nothing in it passes or fails.

The first check times whole processes. It warms each executable once, then measures 11 invocations with a monotonic clock, including launch and captured stdout. Snapshot mode includes an offline conversation, Markdown parsing, layout and one render. Set `BENCH_REPO` to a Git checkout to override `.cache/codex`.

The second check replays work inside one process with `forel --trace WORK SIZE`. `WORK` is one of:

- `typing`: 100 keys below a conversation of `SIZE` messages.
- `panning`: 100 keys that move a diff of `SIZE` changed lines sideways.
- `restore`: a conversation of `SIZE` turns that arrives in pages. `restore-preview` and `restore-full` are the same for the two other ways Codex can hand over a stored conversation.
- `streaming`: one reply below a short conversation that grows to `SIZE` lines of Markdown, 9 to 30 bytes at a time. It has headings, paragraphs, lists and code in Rust and Python.
- `idle`: one minute in which nothing happens, below `SIZE` messages.

The clock is a number the replay moves forward, Codex’s answers are made up on the spot, and every event is painted before the next. It reports the time of one event with its paint, after five events of warmup, together with counts: paints, bytes for the terminal, rebuilt layouts, times a diff was read, rows of it that were cut again, requests and wakeups. For a growing reply it also counts the layouts that continued the reply (`resumes`) and the rows and bytes of Markdown they made again (`resumed_rows`, `resumed_bytes`). It also reports the bytes of text it keeps and the peak memory of the process. `tests/regress_rendering.py` checks the counts, which are the same on every computer. The times have no limits, because they depend on the hardware.

Both checks exclude PTY presentation, model latency and network traffic. The minute of waiting follows the main loop’s schedule for news from Codex, but not its system calls or its helper processes.

## Sample numbers

These come from one Apple Silicon laptop that was otherwise idle, with Blood 0.0.25 and the build that `make build` makes. Expect other figures on other hardware. The tracked-file input was a Codex checkout of 11,456 paths. The benchmark checked equality of both sorted, NUL-delimited result sets.

| Operation | Median | Observed range |
| --- | ---: | ---: |
| Snapshot, 80 × 24 | 2.70 ms | 2.53–3.15 ms |
| Snapshot, 108 × 26 | 2.70 ms | 2.59–2.85 ms |
| Snapshot, 120 × 36 | 2.76 ms | 2.58–2.93 ms |
| Snapshot, 160 × 48 | 2.73 ms | 2.61–3.20 ms |
| Git tracked file list, 11,456 paths | 10.56 ms | 9.32–39.90 ms |
| Blood bfd tracked file list, 11,456 paths | 4.96 ms | 4.61–5.43 ms |

| Replay at 108 × 26 | Size | Median | p95 | Peak memory | Counts |
| --- | ---: | ---: | ---: | ---: | --- |
| Typing, 100 keys | 1,000 messages | 0.02 ms | 0.02 ms | 9.4 MiB | 1 layout |
| | 2,000 messages | 0.03 ms | 0.03 ms | 14.5 MiB | 1 layout |
| Panning, 100 keys | 1,000 changed lines | 0.07 ms | 0.12 ms | 10.9 MiB | 1 reading of the diff, 17 rows cut again for each key |
| | 2,000 changed lines | 0.08 ms | 0.10 ms | 15.6 MiB | 1 reading of the diff, 17 rows cut again for each key |
| Restoring in pages | 2,000 turns | 0.14 ms | 0.20 ms | 11.3 MiB | 43 requests, 3 layouts |
| | 4,000 turns | 0.15 ms | 0.20 ms | 15.5 MiB | 83 requests, 3 layouts |
| A growing reply | 1,000 lines, 1,427 pieces | 0.03 ms | 0.04 ms | 7.7 MiB | 7 rows and 207 bytes laid out again for each piece |
| | 2,000 lines, 2,860 pieces | 0.03 ms | 0.04 ms | 8.8 MiB | 7 rows and 207 bytes for each piece |
| | 4,000 lines, 5,713 pieces | 0.03 ms | 0.04 ms | 11.0 MiB | 7 rows and 207 bytes for each piece |
| Waiting one minute | 1,000 messages | under 0.01 ms | under 0.01 ms | 7.5 MiB | 299 wakeups, 2 paints |
| | 2,000 messages | under 0.01 ms | under 0.01 ms | 8.9 MiB | 299 wakeups, 2 paints |

Panning reads the diff once and cuts only the rows on screen again for each key, so the length of the diff does not decide its time. The counts are the same at both sizes. The median still rose from 0.07 ms to 0.08 ms, and to 0.11 ms at 4,000 lines.

A restored conversation is put together in small parts between events, and shown in three layouts however long it is. The slowest event took 0.23 ms for 2,000 turns and 0.28 ms for 4,000.

A reply that grows is laid out from the start of its last block that stands on its own: one with an empty line before it, outside every list and quote. The rows before that block are kept. Without this each piece costs the whole reply again. Under heavier load that measured 0.43 ms at 1,000 lines and 2.06 ms at 4,000 in the median, and 0.89 ms and 3.90 ms for the last tenth of the pieces, with 515 and 2,056 rows laid out again for each piece. A reply is still laid out whole for every piece once it contains `]:`, because a link defined later changes the words that use it, and from its first chart or local picture on, because what those show depends on more than the text.

The file comparison measures Git and bfd on this index. It cannot establish a Blood versus Rust speedup. The stock Codex engine still supplies inference and tools. A language comparison would need equivalent Rust and Blood workloads, the same input stream, compiler settings, hardware and output checks.

## File finder selection

Auto asks Git for tracked and untracked, non-ignored files. If Git answers, that list is final, even when it is empty. The picker then says **No files. Git lists none here.** Walking the folder instead could offer files that Git leaves out on purpose. Blood’s bfd walker takes over only when Git can’t answer, because the folder is not a repository, Git is not installed or it fails. Git forces the first behavior and never walks. Blood forces a directory walk. Tracked selects bfd’s index reader and can omit newly created files. The explicit choice keeps the measured optimization available to users who want that scope.

The picker caches results until a session change, a finder setting change or `/reload`. No executable is placed on the user’s PATH and the client does not replace commands used by Codex tools.

## Snapshots

`forel --snapshot COLS ROWS KEYS PROFILE` draws one screen for a named terminal. The profile is never read from the environment. No profile means true color without pictures. `mono` has no colors and prints a second block with one letter for each cell: `r` reversed, `R` reversed and bold, `b` bold, `d` dim and `u` underlined. `pixels` can show pictures and adds a reply with one. An unknown name ends with status 2.

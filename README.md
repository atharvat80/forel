# Forel

A full-screen Blood frontend for the installed Codex CLI. The workspace runs natively on Apple Silicon. Codex owns the model connection, ChatGPT login, sandbox, repository instructions, command execution and session history. The agent loop is still Codex.

## Requirements

- macOS on Apple Silicon.
- The [Codex CLI](https://github.com/openai/codex), installed and logged in.

## Install

```sh
curl -fsSL https://raw.githubusercontent.com/atharvat80/forel/main/install.sh | sh
```

The installer needs Git, Make and the Xcode command-line tools with Apple Clang 17 or newer. It:

1. clones the project into a temporary folder,
2. downloads the Blood 0.0.30 compiler and library sources, about 185 MB in all,
3. builds, which takes about two minutes,
4. installs to `~/.local/lib/forel` with a link at `~/.local/bin/forel`,
5. removes the temporary folder.

Set `FOREL_PREFIX` to install under another prefix than `~/.local`, and `FOREL_REF` to build a tag or branch. The installer never edits shell startup files. If `~/.local/bin` is not on your `PATH`, add it yourself or run Forel by its full path.

## Usage

Run `forel` in a project to open the home screen for that folder. Press `Ctrl-Q` to leave. Live prompts can change files and incur provider charges.

```sh
cd /path/to/project
forel
forel "fix the failing test"
```

A prompt after the command is sent as soon as Codex is ready.

| Option | Meaning |
| --- | --- |
| `-m MODEL` | Pick the model. |
| `-C FOLDER` | Work in another folder. |
| `-i FILE` | Attach images. Put `--` between the images and the prompt. |
| `--demo` | Open the offline replay. |
| `-h`, `--help` | List the options. |

The options also work with `resume` and `fork`.

| Subcommand | Meaning |
| --- | --- |
| `forel resume [ID or NAME]` | Open an earlier session. Without an ID or name it lists your sessions first. |
| `forel fork [ID or NAME]` | Open a branch of an earlier session. |
| `forel login` | Sign in. Like `exec`, `logout`, `mcp` and `review`, it passes its arguments and standard streams through to Codex. |

With `resume` and `fork`, `--last` takes the newest session from this folder, and `--all` makes the list and `--last` include every folder. If the session began in another folder, Forel asks where Codex should work. **Settings → Sessions → Folder of an opened session** can answer that for good.

The replay uses the same renderer, input handling and editor as live mode. Click Replay to play or pause, or use `Ctrl-R` to advance. Replay keeps your draft if you try to send it.

### Essential keys

| Key | Action |
| --- | --- |
| `Enter` | Send. `Shift-Enter` adds a line. |
| `Shift-Tab` | Switch between Code and Plan mode. |
| `Ctrl-P` | Search commands. Typing `/` in the composer lists them too. |
| `@`, `$` | Mention a file or plugin, or attach a skill or app. |
| `Ctrl-X b`, `Ctrl-X i` | Go to Sessions or the Inspector. |
| `Ctrl-X p`, `Ctrl-X d` | Open the latest plan or diff. |
| `Esc` | Interrupt a turn and keep the draft. |
| `Ctrl-C` | Clear the focused draft, even while Codex works. With an empty composer, interrupt the turn. |
| `?` in an empty composer | List every shortcut. |
| `Ctrl-Q` | Quit. |

[The guide](docs/guide.md) is the full reference: the workspace and its panes, threads, plans and reviews, approvals, models and tools, voice, and local data.

## Where files live

| What | Where |
| --- | --- |
| The program and its helpers | `~/.local/lib/forel`, with a link at `~/.local/bin/forel` |
| Settings | `${XDG_CONFIG_HOME:-~/.config}/forel/config.json` |
| Personal dictionary | `dictionary.json` beside the settings |
| Saved plans and answers | `${XDG_STATE_HOME:-~/.local/state}/forel/plans/` |
| Downloaded word lists | `${XDG_CACHE_HOME:-~/.cache}/forel/words/`, safe to delete |

Folders are created only when something is first saved. `FOREL_CONFIG=/path/file` uses that file for settings instead, and then keeps the other files beside it as `<file>.plan-<id>`, `<file>.dictionary` and `<file>.words`.

Forel writes in three other places:

- Pictures you paste or drop are copied to `$TMPDIR/forel-images` and `$TMPDIR/forel-image.*`. They stay while conversations refer to them, and the system clears them.
- Drafts opened in your editor, saved diagnostics and worktrees go to `editor`, `feedback` and `worktrees` in Codex’s home, as with Codex itself.
- With **Update word lists** on, which is the default, newer developer word lists are fetched from GitHub once a week.

Sessions, login and model settings belong to Codex and stay in its own folder. See [Local data](docs/guide.md#local-data) for what each file contains.

## Uninstall

```sh
curl -fsSL https://raw.githubusercontent.com/atharvat80/forel/main/install.sh | sh -s -- --uninstall
```

That removes the program. To remove your settings, saved plans and cached word lists as well:

```sh
curl -fsSL https://raw.githubusercontent.com/atharvat80/forel/main/install.sh | sh -s -- --uninstall --purge
```

Files beside a settings file named with `FOREL_CONFIG` are yours to remove.

## Build from source

You need Make, Git and a host C toolchain. On Apple Silicon, Blood requires at least Apple Clang 17 or upstream Clang 18.

```sh
git clone https://github.com/atharvat80/forel && cd forel
make fetch bootstrap build
make install
```

- `make fetch` is the only step that downloads. It gets the Blood source at tag `v0.0.30` into `.cache/blood` and the compiler archive for Apple Silicon, about 185 MB in all.
- `make bootstrap` installs the compiler and standard library under `.build/toolchain`, after checking the archive’s SHA-256 digest and code signature.
- `make build` makes `.build/forel` and its helpers.
- `make install` copies them to `PREFIX`, which defaults to `~/.local`. `make uninstall` removes them again.

No global installation or `PATH` edit is required. The Blood compiler keeps a build cache in `${XDG_CACHE_HOME:-~/.cache}/blood`, which is safe to delete. `make clean` removes the build and keeps the compiler; `make distclean` removes the compiler and the generated `pkg` folder too. `make run` opens the build for this folder and `make demo` the offline replay.

To use your own copies:

- `BLOOD_SOURCE` names another clone that contains the `v0.0.30` tag.
- `BLOOD_ARCHIVE` names the compiler archive if it is elsewhere.
- `BLOOD_SEED=/path/to/blood make bootstrap` builds the compiler from that clone with a trusted Blood 0.0.30 executable, for other hosts.
- `make BLOOD=/path/to/blood build` builds the app directly with an existing compatible compiler.

`make shipped` lists what an installation consists of. `make dev` builds `.build/forel-dev` for faster iteration, `make check` reports type errors, `make lint` checks the Blood code and the Python scripts, and `make test` runs the linters, native tests and scripted terminal tests. Python 3 is used for testing, and uv for linting it. [Development](docs/development.md) describes the test targets, and [architecture](docs/architecture/workspace.md) the design.

## Licence

MIT. See [LICENSE](LICENSE), and [NOTICE](NOTICE) for third-party material. Forel is an independent frontend for OpenAI’s Codex CLI and is not affiliated with OpenAI.

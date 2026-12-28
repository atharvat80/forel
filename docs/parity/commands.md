# Commands compared with Codex

The reference is the Codex tag `rust-v0.180.0`. `make audit` checks that every Forel and stock command name appears here, that each Forel command has a handler, and that both the composer and the palette find it.

## In Forel

| Workflow | Commands | Notes |
| --- | --- | --- |
| Threads | `/new`, `/clear`, `/resume`, `/fork`, `/cd`, `/worktree`, `/archive`, `/delete`, `/rename`, `/sessions`, `/threads`, `/close` | `/threads` is another name for `/sessions`. With Automatic names enabled, `/rename` suggests a name from local text if the title model is unavailable. `/clear` opens a new thread and keeps the old one open. `/cd` continues in another folder and closes the thread it came from. `/worktree` does the same in a new Git worktree, in the pool stock Codex uses. |
| Turns | `/plan`, `/code`, `/compact`, `/review`, `/interrupt`, `/queue`, `/init`, `/recap`, `/last` | Review covers changes since a branch, uncommitted changes, a commit or your own instructions. |
| Earlier messages | `/rewind`, `/find`, `/links`, `/copy`, `/export` | `/export` saves or copies the whole conversation as Markdown. Rewind changes the conversation, never files. |
| Side chats and agents | `/side`, `/btw`, `/agents`, `/questions` | Side chats are temporary. Agents cannot be started or closed by hand. |
| Goals | `/goal` | View, set, `edit`, `pause`, `resume` or `clear`. |
| Model and permissions | `/model`, `/effort`, `/fast`, `/provider`, `/permissions`, `/approval`, `/approve` | `/approval` is another name for `/permissions`. `/approve` allows one retry of something automatic review refused. A model picked from the `/model` list is saved as Codex’s default, unless you choose it with `Tab`. Every other choice lasts for this session and the threads opened from it. |
| Composer | `/mention`, `/skills`, `/attach`, `/detach`, `/editor`, `/spell`, `/voice` | `/voice` takes `mute`, `stop` or `settings`. |
| Reading | `/diff`, `/comments`, `/activity`, `/inspector`, `/focus`, `/usage`, `/status` | `/usage` opens the usage page at this thread. `daily`, `weekly` or `cumulative` goes to that view of the account’s activity. |
| Integrations | `/mcp`, `/apps`, `/plugins`, `/hooks`, `/reload` | Browse and reload. `/mcp login NAME` signs in through the browser, and `/mcp verbose` lists tools and resources. `/plugins` installs, switches and uninstalls plugins. Marketplaces are added in Codex. `/hooks` shows each hook in full, to trust it or switch it. |
| Background terminals | `/ps`, `/stop`, `/clean` | Stopping asks first. |
| Preferences | `/settings`, `/config`, `/theme`, `/title`, `/statusline`, `/vim`, `/pets`, `/pet`, `/help`, `/keymap` | `/pets` offers eleven locally bundled pets and imports from Codex. `/keymap` changes the keys of the actions both programs have, for both. `/help` shows the shortcuts. |
| Session | `/pwd`, `/cwd`, `/feedback`, `/login`, `/codex`, `/quit`, `/exit` | `/codex` continues this thread in the stock terminal. |

## Stock Codex handoff

Use `/codex` for these. Some depend on the build, account or platform.

- Planned: `/warnings`, `/subagents`, `/memories`, `/presets`, `/raw`.
- Left to Codex: `/import`, `/ide`, `/app`, `/persistent`, `/dot`, `/daybreak`, `/experimental`, `/setup-default-sandbox`, `/tui`, `/daemon`, `/rc`, `/debug-config`, `/rollout`, `/test-approval`, `/debug-m-drop`, `/debug-m-update`.
- Outside the app: `/logout` is `forel logout`.

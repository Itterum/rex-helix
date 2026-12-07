# rex-helix

**English** | [Русский](README.ru.md)

An agent-first workspace for [Rex](https://www.superlogical.com/rex) on Windows.
Start with Codex on the left and Yazi on the right. Open Helix or a Git diff only
when you need them, automatically maximized in the same tab.

A small Python/Lua integration using existing tools. This is an experimental,
Windows-focused project; feedback and bug reports are welcome.

## Demo

![Codex and Yazi workspace, opening a file in Helix, reviewing a Git diff, and maximizing panes](docs/demo/rex-helix-demo.gif)

28-second demo with English captions and no audio, recorded on a sample project.
[Watch or download the MP4](docs/demo/rex-helix-demo.mp4).

## Requirements

- Python 3.10+ and `python` on PATH. No additional Python packages are required.
- Rex, Codex CLI, Yazi and Git, with `rex`, `codex`, `yazi` and `git` on PATH.
- Helix (`hx`) for editing files.
- `less` for diff viewing, included with Git for Windows; make sure it is on PATH.
- PowerShell 7 (`pwsh.exe`) for the optional terminal shortcut.

The bundled Yazi plugins are pinned to a revision tested with Yazi 26.9.1.
Open Rex and create or select a session before launching a workspace.

## Quick start

```powershell
git clone https://github.com/Itterum/rex-helix.git
cd rex-helix
python .\rex_helix.py D:\Projects\my-project
```

To enable the short command from any directory:

```powershell
.\install-command.ps1
rex-helix .
rex-helix D:\Projects\my-project
```

The installer adds this checkout to your user PATH; administrator access is not
required. The command works immediately in the terminal running the installer.
Restart other open terminals/Rex to pick up the updated PATH. Keep the checkout
on disk; run the installer again if you move it. The project you work on lives
separately from this checkout.

With no directory argument, the current directory is used. Run `rex-helix --help`
for options. Each launch creates a new tab with Codex (75%) and Yazi (25%), with
focus in Codex. It sends no prompt automatically and uses your existing Codex
settings and permissions. Helix, diff and extra terminals are not started yet.

For the editor-first layout:

```powershell
rex-helix . --editor
```

Inside a Rex terminal, the launcher uses that terminal's session. If you run it
outside Rex and multiple sessions exist, choose one explicitly:

```powershell
rex ls
rex-helix D:\Projects\my-project --session NAME
```

## Work and personal Codex configurations

```powershell
rex-helix . --profile work
rex-helix D:\Projects\my-project --profile personal
```

`-p` is a shorthand for `--profile`. These options select a **CODEX_HOME directory**,
not a named configuration profile passed to Codex's own `--profile` option:

| Workspace profile | Codex home |
| --- | --- |
| `work` | `%USERPROFILE%\.codex` |
| `personal` | `%USERPROFILE%\.codex-personal` |

An explicitly selected directory must already exist. The tab title includes
`[work]` or `[personal]` when a profile is selected explicitly or automatically.

Without a flag, a Rex session named exactly `work` or `personal` automatically
selects the matching profile if its directory exists. Inside either session,
just run `rex-helix .`. This also works with `rex-helix . --session work`.

An explicit `--profile` takes priority. If the session name does not match, or
the matching directory does not exist, the launcher uses the calling terminal's
`CODEX_HOME`, falling back to `%USERPROFILE%\.codex` when it is unset.

The selected home is explicitly passed to the Codex process, even if the Rex
server started with a different environment. Work and personal workspaces can
run simultaneously. The launcher does not rewrite your parent environment,
configuration or authentication files.

Profile selection applies to the agent launched in this tab. Separately launching
Codex in an extra terminal uses that terminal's configuration; use `codex-work` or
`codex-personal` if you have configured those commands separately. These wrappers
are not installed by this repository. `--profile` cannot be combined with `--editor`.

## Everyday use

| Where | Keys | Action |
| --- | --- | --- |
| Yazi | `j` / `k`, arrows | Select a file |
| Yazi | Enter or `o` | Enter a directory, or open a file in Helix and maximize it |
| Yazi | `h` | Parent directory |
| Yazi | `a` | Create a file; end the name with `/` to create a directory |
| Yazi | `r` | Rename |
| Yazi | `y` / `x`, then `p` | Copy / cut, then paste |
| Yazi | `g`, then `x` | Open the selected file's Git diff and maximize it |
| Rex | Ctrl+Shift+Enter | Toggle maximize and restore the full layout |
| Rex | Ctrl+Shift+J | Open PowerShell below the selected pane; requires the setup below |
| Rex | Ctrl+Shift+L | Open Lazygit in the selected pane's directory and maximize it; requires the setup below |
| Helix | Space, then `b` | Choose an open buffer |
| Helix | `:w` / `:qa` | Save / quit |
| Diff | `j` / `k`, PageUp / PageDown | Scroll |
| Diff | `g` / `G`, `q` | Start / end of file, close diff |

Each tab reuses one Helix pane and one diff pane. Switching files preserves
unsaved Helix buffers. Closing a tool lets the next request recreate it.
Maximizing a pane leaves the other processes running. Restore the layout to
choose another file in Yazi or return to Codex.

Tabs and sessions keep independent tool panes. Closing the primary Codex pane
removes the anchor used by its Yazi sidebar; start a new workspace in that case.

## Git status and diff

Bundled Yazi plugins:

| Plugin | Use |
| --- | --- |
| `git` | Colored status signs: `M` modified, `S` staged, `A` added to the index, `?` untracked, `D` deleted |
| `vcs-files` | `g`, then `v`: show changed and new files. Ctrl+S in Yazi returns to the normal directory |
| `jump-to-char` | `g`, then `j`, then a filename's first character: jump to it; repeat for the next match |

Sequence keys are pressed one after another. The ordinary filter on `f` is
preserved. Files from the Git changes list also open in the linked Helix pane.
The changes-list plugin requires a repository with at least one commit.
Plugins are bundled, so no separate download is needed. Their upstream revision
and licenses are recorded in [yazi/plugins](yazi/plugins/README.md).

Diff compares the **saved file on disk against HEAD**, including staged and
unstaged changes. Untracked files are shown entirely as additions. This includes
changes made before the current agent session; it does not isolate an agent's
last task. Unsaved Helix buffers are not included.

Requesting the diff again with `g`, `x` refreshes the snapshot. It does not update
continuously. Clean files display `No changes`; files outside Git produce an
error. Snapshots are stored under `%LocalAppData%\rex-helix\diffs`.

## Optional terminal and Lazygit shortcuts

Ctrl+Shift+J opens PowerShell below the selected pane, using 30% of its height
and the working directory of its process. Focus moves to the new terminal.
This shortcut applies throughout Rex and preserves its existing split commands.

Ctrl+Shift+L opens a new Lazygit pane in the selected pane's working directory
and maximizes it. Use Ctrl+Shift+Enter to restore the layout, or `q` to quit
Lazygit. Lazygit must be on PATH (`winget install JesseDuffield.lazygit`).

To install it on another PC:

1. Copy [rex/terminal.lua](rex/terminal.lua) to `%AppData%\rex\rex_helix.lua`.
2. Add this line to `%AppData%\rex\init.lua`, creating the directory/file if needed:

```lua
require("rex_helix")
```

3. Run `rex config check`, then `rex config reload`.

If you use `REX_CONFIG`, put the module beside that configuration file instead.
PowerShell 7 must be on PATH. Check that Ctrl+Shift+J and Ctrl+Shift+L are free in your own Rex
settings and system utilities before enabling it.

## Optional Python support in Helix

For completion, navigation and type checking with Pyright, and linting and
formatting with Ruff, install the tools (requires Node.js/npm and uv):

```powershell
npm install -g pyright
uv tool install ruff
```

Merge [helix/languages.toml](helix/languages.toml) into
`%AppData%\helix\languages.toml`, preserving your other language settings.
If Python entries already exist, update them instead of duplicating them.
Ensure `pyright-langserver` and `ruff` are on PATH, then reopen Helix.
Verify with `hx --health python`. Python files are formatted by Ruff on save;
the launcher does not install or change these optional editor settings.

## Current limitations

- Local Windows processes only; remote Rex sessions and other operating systems
  have not been implemented or tested.
- Helix keeps its existing configuration. Yazi uses the bundled configuration
  directory without modifying your global Yazi files.
- Enter and `o` operate on the hovered file; opening multiple selected files is
  not implemented.
- Opening a file in an existing Helix pane returns it to normal mode and closes
  unfinished dialogs. Absolute-path completion through very large directories
  can be slow on Windows.
- Already running Yazi panes do not automatically reload these configuration
  files. Open a new workspace after an update.

## Tests

```powershell
python -m unittest -v
$env:REX_HELIX_INTEGRATION = '1'
python -X utf8 -m unittest -v
```

Integration tests create and close only their own temporary Rex sessions. They
exercise navigation, Git plugins, paths with spaces and Unicode, unsaved buffers,
lazy tools, pane reuse, maximize and profile isolation. They use a local idle
process in place of Codex and send no requests to an agent.

## License

[MIT](LICENSE) — Copyright (c) 2026 Itterum.

Bundled third-party Yazi plugins retain their original copyright notices and
MIT licenses. See [yazi/plugins](yazi/plugins/README.md).

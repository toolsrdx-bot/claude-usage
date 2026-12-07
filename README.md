# claude-usage

Claude Code usage dashboard: official OAuth quota, `ccusage` history, and Happy Hour
windows, with a terminal CLI, a statusline, and a VS Code extension in front of it.

Extracted from the `claude-usage/` directory of `infra-monitoring`, with its commit
history intact.

```
ccusage-web.py           the dashboard web service (serves JSON + HTML on :8754)
usage                    terminal CLI - quota and cost at a glance
claude-statusline.py     one-line status output for a shell prompt or statusline
systemd/                 unit file to run the dashboard as a user service
vscode-extension/        VS Code extension that embeds the dashboard in a tab
```

Everything else reads from the dashboard service, so **start that first**; the CLI,
statusline, and extension are all clients of it.

## Quick install (Linux)

```bash
git clone https://github.com/toolsrdx-bot/claude-usage.git
cd claude-usage
./install.sh
```

Run it from a VS Code terminal, local or Remote-SSH, so `code` installs the extension
into the VS Code you are using. It copies the scripts to `~/.local/bin`, enables the
`ccusage-web` user service, and installs the extension. After a `git pull`, run it
again to pick up changes. Then run **Developer: Reload Window**.

The sections below cover each piece by hand.

---

## 1. Run the dashboard

```bash
python3 ccusage-web.py
```

It listens on port 8754 by default. Two environment variables change that:

| Variable | Default | Purpose |
|---|---|---|
| `CCUSAGE_PORT` | `8754` | Port to listen on |
| `CCUSAGE_HOST` | all interfaces | Bind address. Set to `127.0.0.1` to keep it local-only |

```bash
CCUSAGE_HOST=127.0.0.1 CCUSAGE_PORT=8754 python3 ccusage-web.py
```

Set `CCUSAGE_HOST=127.0.0.1` unless you deliberately want the dashboard reachable
from other machines. It exposes your usage and cost data with no authentication.

### As a systemd user service (Linux)

```bash
mkdir -p ~/.local/bin ~/.config/systemd/user
cp ccusage-web.py ~/.local/bin/
cp systemd/ccusage-web.service ~/.config/systemd/user/

systemctl --user daemon-reload
systemctl --user enable --now ccusage-web
systemctl --user status ccusage-web
```

The unit runs `python3 %h/.local/bin/ccusage-web.py` and restarts on failure, so the
copy into `~/.local/bin` is required.

---

## 2. Terminal CLI

```bash
./usage
```

Prints quota windows and cost as coloured bars. It reads `http://localhost:8754`, so
the dashboard must be running. Put it on your `PATH` to call it from anywhere:

```bash
install -m 755 usage ~/.local/bin/usage
```

---

## 3. Statusline

`claude-statusline.py` emits a single compact line, for a shell prompt, tmux status,
or an editor statusline. It also reads the dashboard service.

```bash
python3 claude-statusline.py
```

---

## 4. VS Code extension

Opens the dashboard as a tab inside VS Code, with an activity-bar icon, a status-bar
**Usage** button, and two commands: **Claude Usage: Open Dashboard** and
**Claude Usage: Refresh**.

Build a `.vsix` (Python only, no Node needed) and install it:

```bash
python3 vscode-extension/build_vsix.py      # prints the .vsix path
code --install-extension vscode-extension/claude-usage-0.0.1.vsix --force
```

Without `code` on the PATH, use the Extensions view, then **...**, then
**Install from VSIX...** in VS Code.

Do not just copy the folder into `~/.vscode/extensions`. Current VS Code only loads
extensions listed in that directory's `extensions.json`, so a copied folder is silently
ignored. `--install-extension` registers it.

Then run **Developer: Reload Window** from the command palette.

The extension points at `http://localhost:8754`. If you changed `CCUSAGE_PORT`, the
dashboard URL in `extension.js` needs the same change.

---

## Requirements

- Python 3 with the standard library only; the scripts import no third-party packages.
- Claude Code installed locally, since usage data is read from its own files.
- The dashboard service running, for every other component.

## Notes

`systemd/` and the shell snippets above assume Linux. The Python scripts themselves
are portable, so the dashboard and CLI run on Windows and macOS; only the service
installation differs.

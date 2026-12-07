# Claude Usage — VS Code extension

Opens the local `ccusage-web` dashboard (http://localhost:8754) as a tab in the
VS Code editor area.

- Activity-bar icon (bar chart) → opens the dashboard in the centre editor
- Status-bar button **Usage** (bottom right)
- Command palette: **Claude Usage: Open Dashboard** / **Claude Usage: Refresh**

Requires the `ccusage-web` service to be running.

## Install

From the repo root, `./install.sh` does everything. For the extension alone:

```bash
python3 vscode-extension/build_vsix.py
code --install-extension vscode-extension/claude-usage-0.0.1.vsix --force
```

Copying this folder into `~/.vscode/extensions/` does **not** work on current VS Code,
because the extension is never registered.

# Claude Usage — VS Code extension

Opens the local `ccusage-web` dashboard (http://localhost:8754) as a tab in the
VS Code editor area.

- Activity-bar icon (bar chart) → opens the dashboard in the centre editor
- Status-bar button **Usage** (bottom right)
- Command palette: **Claude Usage: Open Dashboard** / **Claude Usage: Refresh**

Requires the `ccusage-web` service to be running.

## Install

```bash
cd claude-usage/vscode-extension
npx -y @vscode/vsce package --allow-missing-repository -o claude-usage.vsix
code --install-extension claude-usage.vsix
```

Or copy this folder to `~/.vscode/extensions/local.claude-usage-0.0.1/` and
run **Developer: Reload Window**.

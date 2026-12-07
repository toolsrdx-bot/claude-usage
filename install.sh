#!/usr/bin/env bash
# Install everything for the current user: dashboard service, `usage` CLI, VS Code extension.
# Run it from a VS Code terminal (local or Remote-SSH) so `code` installs into the right VS Code.
set -euo pipefail
cd "$(dirname "$0")"

mkdir -p ~/.local/bin
install -m 755 ccusage-web.py usage claude-statusline.py ~/.local/bin/

if command -v systemctl >/dev/null && systemctl --user show-environment >/dev/null 2>&1; then
  mkdir -p ~/.config/systemd/user
  cp systemd/ccusage-web.service ~/.config/systemd/user/
  systemctl --user daemon-reload
  systemctl --user enable ccusage-web
  systemctl --user restart ccusage-web
  echo "dashboard: ccusage-web service running on :8754"
else
  echo "no systemd user session; start the dashboard with: python3 ~/.local/bin/ccusage-web.py"
fi

vsix="$(python3 vscode-extension/build_vsix.py)"
if command -v code >/dev/null; then
  code --install-extension "$vsix" --force
  echo "extension installed; run 'Developer: Reload Window' in VS Code"
else
  echo "'code' not on PATH. In VS Code: Extensions view > ... > Install from VSIX... > $vsix"
fi

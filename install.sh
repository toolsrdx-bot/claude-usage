#!/usr/bin/env bash
# Install everything for the current user: dashboard service, `usage` CLI, VS Code extension.
# Linux (systemd) and macOS (launchd). Run it from a VS Code terminal (local or Remote-SSH)
# so `code` installs into the right VS Code.
set -euo pipefail
cd "$(dirname "$0")"

mkdir -p ~/.local/bin
install -m 755 ccusage-web.py usage claude-statusline.py ~/.local/bin/

if [ "$(uname)" = Darwin ]; then
  label=com.claude-usage.ccusage-web
  plist=~/Library/LaunchAgents/$label.plist
  mkdir -p ~/Library/LaunchAgents ~/Library/Logs
  # launchd starts with a bare PATH; keep this shell's so npx (Homebrew/nvm node) is found
  cat > "$plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$label</string>
  <key>ProgramArguments</key><array>
    <string>$(command -v python3)</string><string>$HOME/.local/bin/ccusage-web.py</string>
  </array>
  <key>EnvironmentVariables</key><dict>
    <key>PATH</key><string>$PATH</string>
    <key>CCUSAGE_PORT</key><string>8754</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardErrorPath</key><string>$HOME/Library/Logs/ccusage-web.log</string>
</dict></plist>
EOF
  launchctl bootout "gui/$(id -u)/$label" 2>/dev/null || true
  launchctl bootstrap "gui/$(id -u)" "$plist"
  echo "dashboard: launchd agent $label running on :8754"
  echo "first quota fetch may show a Keychain prompt for 'Claude Code-credentials': choose Always Allow"
elif command -v systemctl >/dev/null && systemctl --user show-environment >/dev/null 2>&1; then
  mkdir -p ~/.config/systemd/user
  cp systemd/ccusage-web.service ~/.config/systemd/user/
  systemctl --user daemon-reload
  systemctl --user enable ccusage-web
  systemctl --user restart ccusage-web
  echo "dashboard: ccusage-web service running on :8754"
else
  echo "no service manager found; start the dashboard with: python3 ~/.local/bin/ccusage-web.py"
fi

vsix="$(python3 vscode-extension/build_vsix.py)"
code_bin="$(command -v code || true)"
mac_code="/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code"
[ -z "$code_bin" ] && [ -x "$mac_code" ] && code_bin="$mac_code"
if [ -n "$code_bin" ]; then
  "$code_bin" --install-extension "$vsix" --force
  echo "extension installed; run 'Developer: Reload Window' in VS Code"
else
  echo "'code' not found. In VS Code: Extensions view > ... > Install from VSIX... > $vsix"
fi

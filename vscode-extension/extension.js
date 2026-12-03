const vscode = require('vscode');
const URL = 'http://localhost:8754';

function html() {
  return `<!DOCTYPE html><html><head>
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; frame-src http://localhost:8754 http://127.0.0.1:8754; style-src 'unsafe-inline';">
<style>html,body{margin:0;padding:0;height:100%;overflow:hidden}iframe{border:0;width:100%;height:100vh}</style>
</head><body><iframe src="${URL}/?t=${Date.now()}"></iframe></body></html>`;
}

let panel;
function openPanel() {
  if (panel) { panel.reveal(vscode.ViewColumn.One); return; }
  panel = vscode.window.createWebviewPanel('claudeUsage.panel', 'Claude Usage',
    vscode.ViewColumn.One, { enableScripts: true, retainContextWhenHidden: true });
  panel.iconPath = vscode.Uri.file(__dirname + '/media/icon.svg');
  panel.webview.html = html();
  panel.onDidDispose(() => { panel = undefined; });
}

function activate(ctx) {
  // Activity-bar icon: clicking it opens the dashboard in the centre editor, then hides the sidebar view
  ctx.subscriptions.push(vscode.window.registerWebviewViewProvider('claudeUsage.view', {
    resolveWebviewView(v) {
      v.webview.html = '<body style="padding:8px">Opening Claude Usage…</body>';
      const go = () => {
        openPanel();
        vscode.commands.executeCommand('workbench.view.explorer');
      };
      go();
      v.onDidChangeVisibility(() => { if (v.visible) go(); });
    }
  }));

  // Status-bar button
  const sb = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 100);
  sb.text = '$(graph) Usage';
  sb.tooltip = 'Open Claude Usage dashboard';
  sb.command = 'claudeUsage.open';
  sb.show();

  ctx.subscriptions.push(sb,
    vscode.commands.registerCommand('claudeUsage.open', openPanel),
    vscode.commands.registerCommand('claudeUsage.refresh', () => { if (panel) panel.webview.html = html(); else openPanel(); }),
    vscode.commands.registerCommand('claudeUsage.openFull', openPanel));
}
module.exports = { activate, deactivate() {} };

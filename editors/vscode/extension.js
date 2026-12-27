'use strict';

const vscode = require('vscode');
const { LanguageClient, ErrorAction, CloseAction } = require('vscode-languageclient/node');
const { localWorkspace, resolveSdk, serverEnvironment } = require('./policy');

let client;
let queue = Promise.resolve();

function serial(action) {
  const next = queue.then(action);
  queue = next.catch(() => {});
  return next;
}

function report(error) {
  vscode.window.showErrorMessage('Moraine: ' + error.message);
  return false;
}

async function stop() {
  const old = client;
  client = undefined;
  if (old) await old.dispose();
  return true;
}

async function start() {
  const folder = localWorkspace(vscode.workspace.isTrusted, vscode.workspace.workspaceFolders, vscode.env.remoteName);
  // Never use a setting from the workspace repository, even in trusted mode.
  const sdk = resolveSdk(vscode.workspace.getConfiguration('moraine').inspect('sdkPath')?.globalValue);
  await stop();
  const serverOptions = {
    command: sdk.command,
    args: ['lsp'], // Omit transport flag: the executable defaults to stdio and accepts no --stdio argument.
    options: { cwd: sdk.root, shell: false, env: serverEnvironment(process.env) }
  };
  const clientOptions = {
    workspaceFolder: folder,
    documentSelector: [
      { scheme: 'file', language: 'moraine', pattern: '**/*.mor' },
      { scheme: 'file', language: 'moraine-zh', pattern: '**/*.zh' }
    ],
    errorHandler: {
      error: () => ({ action: ErrorAction.Shutdown }),
      closed: () => ({ action: CloseAction.DoNotRestart })
    },
    initializationFailedHandler: () => false
  };
  client = new LanguageClient('moraine', 'Moraine Language Server', serverOptions, clientOptions);
  try {
    await client.start();
  } catch (error) {
    await stop().catch(() => {});
    throw error;
  }
  vscode.window.setStatusBarMessage('Moraine language server connected', 3000);
  return true;
}

function activate(context) {
  context.subscriptions.push(
    vscode.commands.registerCommand('moraine.selectSdk', async () => {
      try {
        const chosen = await vscode.window.showOpenDialog({ canSelectFiles: false, canSelectFolders: true, canSelectMany: false, title: 'Select trusted Moraine SDK folder' });
        if (!chosen || chosen[0].scheme !== 'file') return false;
        const sdk = resolveSdk(chosen[0].fsPath);
        await serial(async () => {
          await stop();
          await vscode.workspace.getConfiguration('moraine').update('sdkPath', sdk.root, vscode.ConfigurationTarget.Global);
        });
        vscode.window.showInformationMessage('Moraine SDK selected. Run “Moraine: Start Language Server” in a trusted local project.');
        return true;
      } catch (error) { return report(error); }
    }),
    vscode.commands.registerCommand('moraine.startServer', () => serial(start).catch(report)),
    vscode.commands.registerCommand('moraine.stopServer', () => serial(stop).catch(report)),
    vscode.workspace.onDidChangeWorkspaceFolders(() => { void serial(stop).catch(report); })
  );
  // Passive on activation: user must explicitly select/start a trusted SDK.
}

function deactivate() { return serial(stop); }
module.exports = { activate, deactivate };

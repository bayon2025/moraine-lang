'use strict';
// Executed only by an isolated VS Code extension test host, never by users' projects.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vscode = require('vscode');

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
async function waitFor(predicate, description) {
  const deadline = Date.now() + 20000;
  while (Date.now() < deadline) {
    const result = predicate();
    if (result) return result;
    await sleep(100);
  }
  throw new Error('Timed out: ' + description);
}

async function run() {
  const sdk = process.env.MORAINE_TEST_SDK;
  const receipt = process.env.MORAINE_TEST_RESULT;
  assert.ok(sdk && receipt, 'test requires explicit temporary fixture paths');
  const root = vscode.workspace.workspaceFolders[0].uri.fsPath;
  const zh = await vscode.workspace.openTextDocument(vscode.Uri.file(path.join(root, '中文草稿.zh')));
  const native = await vscode.workspace.openTextDocument(vscode.Uri.file(path.join(root, 'native.mor')));
  const before = fs.readFileSync(zh.uri.fsPath);
  try {
    const ext = vscode.extensions.getExtension('moraine-local.moraine-language');
    assert.ok(ext); await ext.activate();
    await vscode.window.showTextDocument(zh);
    assert.equal(zh.languageId, 'moraine-zh');
    assert.equal(native.languageId, 'moraine');
    await sleep(500);
    assert.equal(vscode.languages.getDiagnostics(zh.uri).length, 0, 'activation must be passive');
    await vscode.workspace.getConfiguration('moraine').update('sdkPath', sdk, vscode.ConfigurationTarget.Global);
    assert.equal(await vscode.commands.executeCommand('moraine.startServer'), true);
    const error = await waitFor(() => vscode.languages.getDiagnostics(zh.uri).find(d => d.source === 'moraine-zh'), 'real Chinese diagnostic');
    assert.match(error.message, /expected i32, found bool/);
    assert.equal(zh.getText(error.range), '真');
    const edit = new vscode.WorkspaceEdit(); edit.replace(zh.uri, error.range, '1');
    assert.equal(await vscode.workspace.applyEdit(edit), true);
    await waitFor(() => vscode.languages.getDiagnostics(zh.uri).length === 0, 'unsaved Chinese recovery');
    assert.ok(zh.isDirty); assert.deepEqual(fs.readFileSync(zh.uri.fsPath), before);
    await vscode.window.showTextDocument(native);
    const needle = native.getText().lastIndexOf('helper');
    const location = await vscode.commands.executeCommand('vscode.executeDefinitionProvider', native.uri, native.positionAt(needle + 1));
    assert.ok(location?.some(l => (l.uri || l.targetUri).toString() === native.uri.toString()), 'native definition');
    assert.ok(!fs.existsSync(path.join(root, 'executed-forbidden-sdk')), 'workspace-supplied SDK must not run');
    assert.ok(!fs.existsSync(path.join(root, '.moraine')), 'server must not build');
    assert.equal(await vscode.commands.executeCommand('moraine.stopServer'), true);
    assert.equal(vscode.languages.getDiagnostics(zh.uri).length, 0);
    fs.writeFileSync(receipt, 'PASS actual VS Code extension host: passive activation, Chinese syntax/type range + unsaved recovery, native definition, ignored workspace SDK, no build, clean stop\n');
  } catch (error) {
    fs.writeFileSync(receipt, 'FAIL ' + (error.stack || error.message) + '\n');
    throw error;
  } finally {
    await vscode.commands.executeCommand('moraine.stopServer');
  }
}
module.exports = { run };

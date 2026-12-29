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
    const draft = new vscode.WorkspaceEdit();
    draft.replace(zh.uri, new vscode.Range(zh.positionAt(0), zh.positionAt(zh.getText().length)),
      '函数 主() 返回 整数\n    设 用户姓名 = 42\n    输出 用户姓明\n    返回 0\n');
    assert.ok(await vscode.workspace.applyEdit(draft));
    const typo = await waitFor(() => vscode.languages.getDiagnostics(zh.uri).find(d => d.code === 'E1002'), 'typo');
    const fixes = await vscode.commands.executeCommand('vscode.executeCodeActionProvider', zh.uri, typo.range, 'quickfix');
    const fix = fixes.find(item => item.title === '将「用户姓明」改为「用户姓名」');
    assert.ok(fix?.edit, 'Chinese quick fix');
    assert.ok(await vscode.workspace.applyEdit(fix.edit));
    await waitFor(() => vscode.languages.getDiagnostics(zh.uri).length === 0, 'quick fix recovery');
    assert.match(zh.getText(), /输出 用户姓名/);
    assert.deepEqual(fs.readFileSync(zh.uri.fsPath), before);
    const buffer = new vscode.WorkspaceEdit();
    buffer.replace(zh.uri, new vscode.Range(zh.positionAt(0), zh.positionAt(zh.getText().length)),
      '结构 用户资料 映射 模型.User\n    编号: 整数\n函数 测试(用户编号: 整数) 返回 整数\n    设 数据 = 用户资料.\n    返回 用户编\n');
    assert.ok(await vscode.workspace.applyEdit(buffer));
    const suggest = async (row, trigger) => {
      const result = await vscode.commands.executeCommand('vscode.executeCompletionItemProvider',
        zh.uri, zh.lineAt(row).range.end, trigger);
      return result.items.map(item => typeof item.label === 'string' ? item.label : item.label.label);
    };
    const methods = await suggest(3, '.');
    for (const name of ['查询', '创建', '更新', '删除']) assert.ok(methods.includes(name), name);
    assert.ok((await suggest(4)).includes('用户编号'), 'Chinese parameter completion');
    assert.deepEqual(fs.readFileSync(zh.uri.fsPath), before);
    const navigation = new vscode.WorkspaceEdit();
    navigation.replace(zh.uri, new vscode.Range(zh.positionAt(0), zh.positionAt(zh.getText().length)),
      '函数 主() 返回 整数\n    返回 合计(1, 2)\n函数 合计(甲: 整数, 乙: 整数) 返回 整数\n    返回 甲 + 乙\n');
    assert.ok(await vscode.workspace.applyEdit(navigation));
    await waitFor(() => vscode.languages.getDiagnostics(zh.uri).length === 0, 'Chinese navigation draft');
    const call = zh.positionAt(zh.getText().indexOf('合计') + 1);
    const targets = await vscode.commands.executeCommand('vscode.executeDefinitionProvider', zh.uri, call);
    assert.ok(targets.some(t => (t.range || t.targetRange).start.line === 2), 'Chinese F12');
    const tips = await vscode.commands.executeCommand('vscode.executeHoverProvider', zh.uri, call);
    const hoverText = tips.flatMap(tip => tip.contents).map(part => part.value ?? part).join(' ');
    assert.match(hoverText, /乙.*整数/, 'Chinese hover ' + hoverText);
    const help = await vscode.commands.executeCommand('vscode.executeSignatureHelpProvider',
      zh.uri, zh.positionAt(zh.getText().indexOf('2)')), ',');
    assert.equal(help.activeParameter, 1);
    assert.equal(help.signatures[0].parameters[1].label, '乙: 整数');
    assert.deepEqual(fs.readFileSync(zh.uri.fsPath), before);
    const unformatted = new vscode.WorkspaceEdit();
    unformatted.replace(zh.uri, zh.lineAt(1).range, '    返回  合计(1,2)  ');
    assert.ok(await vscode.workspace.applyEdit(unformatted));
    const edits = await vscode.commands.executeCommand('vscode.executeFormatDocumentProvider',
      zh.uri, { tabSize: 2, insertSpaces: false });
    assert.ok(edits?.length, 'Chinese formatting edits');
    const formatted = new vscode.WorkspaceEdit();
    formatted.set(zh.uri, edits);
    assert.ok(await vscode.workspace.applyEdit(formatted));
    assert.equal(zh.lineAt(1).text, '    返回 合计(1, 2)');
    assert.deepEqual(fs.readFileSync(zh.uri.fsPath), before);
    const param = zh.positionAt(zh.getText().lastIndexOf('乙'));
    const refs = await vscode.commands.executeCommand('vscode.executeReferenceProvider', zh.uri, param);
    assert.equal(refs.filter(r => r.uri.toString() === zh.uri.toString()).length, 2);
    const rename = await vscode.commands.executeCommand('vscode.executeDocumentRenameProvider', zh.uri, param, '第二项');
    assert.ok(await vscode.workspace.applyEdit(rename));
    assert.match(zh.getText(), /第二项: 整数/);
    assert.match(zh.getText(), /甲 \+ 第二项/);
    assert.deepEqual(fs.readFileSync(zh.uri.fsPath), before);
    if (process.env.MORAINE_TEST_REST) {
      const rest = await vscode.workspace.openTextDocument(vscode.Uri.file(path.join(root, 'rest', 'main.zh')));
      await vscode.window.showTextDocument(rest);
      const member = rest.positionAt(rest.getText().indexOf('serve_rest_dev'));
      const list = await vscode.commands.executeCommand('vscode.executeCompletionItemProvider', rest.uri, member, '.');
      assert.ok(list.items.some(i => i.label === 'serve_rest_dev'));
      const defs = await vscode.commands.executeCommand('vscode.executeDefinitionProvider', rest.uri, member);
      assert.ok(defs.some(d => (d.uri || d.targetUri).fsPath.endsWith('/vendor/recordcrud/api.mor')));
    }
    await vscode.window.showTextDocument(native);
    const needle = native.getText().lastIndexOf('helper');
    const location = await vscode.commands.executeCommand('vscode.executeDefinitionProvider', native.uri, native.positionAt(needle + 1));
    assert.ok(location?.some(l => (l.uri || l.targetUri).toString() === native.uri.toString()), 'native definition');
    assert.ok(!fs.existsSync(path.join(root, 'executed-forbidden-sdk')), 'workspace-supplied SDK must not run');
    assert.ok(!fs.existsSync(path.join(root, '.moraine')), 'server must not build');
    assert.equal(await vscode.commands.executeCommand('moraine.stopServer'), true);
    assert.equal(vscode.languages.getDiagnostics(zh.uri).length, 0);
    fs.writeFileSync(receipt, 'PASS actual VS Code extension host: passive activation, Chinese syntax/type range + unsaved recovery, Chinese quick fix, completions, F12/hover/signature help, unsaved formatting, references, rename, native definition, ignored workspace SDK, no build, clean stop\n');
  } catch (error) {
    fs.writeFileSync(receipt, 'FAIL ' + (error.stack || error.message) + '\n');
    throw error;
  } finally {
    await vscode.commands.executeCommand('moraine.stopServer');
  }
}
module.exports = { run };

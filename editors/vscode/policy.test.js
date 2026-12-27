'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { localWorkspace, resolveSdk, serverEnvironment } = require('./policy');

test('single trusted local workspace only', () => {
  const folder = { uri: { scheme: 'file' } };
  assert.equal(localWorkspace(true, [folder], undefined, 'darwin'), folder);
  for (const args of [[false, [folder], undefined, 'linux'], [true, [], undefined, 'linux'],
    [true, [folder, folder], undefined, 'linux'], [true, [folder], 'ssh-remote', 'linux'],
    [true, [folder], undefined, 'win32'], [true, [{ uri: { scheme: 'untitled' } }], undefined, 'linux']]) {
    assert.throws(() => localWorkspace(...args));
  }
});

test('approved absolute directory and regular executable, not a shell expression or symlink executable', (t) => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'Moraine 中文 '));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  for (const name of ['moraine', 'moraine.py', 'moraine_version.py']) fs.writeFileSync(path.join(root, name), '', { mode: 0o700 });
  const expected = fs.realpathSync(root);
  assert.deepEqual(resolveSdk(root), { root: expected, command: path.join(expected, 'moraine') });
  for (const invalid of [undefined, '', './moraine', 'moraine; echo bad', root + '\0']) assert.throws(() => resolveSdk(invalid));
  fs.chmodSync(path.join(root, 'moraine'), 0o600);
  assert.throws(() => resolveSdk(root));
  fs.unlinkSync(path.join(root, 'moraine'));
  fs.symlinkSync(path.join(root, 'moraine.py'), path.join(root, 'moraine'));
  assert.throws(() => resolveSdk(root));
});

test('server environment excludes secrets and injected Python settings and relative PATH', () => {
  assert.deepEqual(serverEnvironment({ PATH: '/usr/local/bin:.:/usr/bin:relative::/bin', LANG: 'en_US.UTF-8',
    GITHUB_TOKEN: 'synthetic', PYTHONPATH: '/malicious', PYTHONHOME: '/malicious', OPENAI_API_KEY: 'synthetic' }),
    { PYTHONDONTWRITEBYTECODE: '1', PYTHONNOUSERSITE: '1', LANG: 'en_US.UTF-8', PATH: '/usr/local/bin:/usr/bin:/bin' });
});

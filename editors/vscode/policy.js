'use strict';

const fs = require('node:fs');
const path = require('node:path');

function localWorkspace(trusted, folders, remoteName, platform = process.platform) {
  if (!trusted) throw new Error('Trust the workspace before starting the language server.');
  if (remoteName || !['darwin', 'linux'].includes(platform)) {
    throw new Error('Moraine SDK preview supports a local macOS or Linux workspace.');
  }
  if (!Array.isArray(folders) || folders.length !== 1 || folders[0].uri.scheme !== 'file') {
    throw new Error('Open one local project folder to connect the SDK.');
  }
  return folders[0];
}

function resolveSdk(value) {
  if (typeof value !== 'string' || !path.isAbsolute(value) || value.includes('\0')) {
    throw new Error('Select the absolute path of your trusted local Moraine SDK.');
  }
  const root = fs.realpathSync(value);
  if (!fs.statSync(root).isDirectory()) throw new Error('SDK path is not a directory.');
  const command = path.join(root, 'moraine');
  for (const name of ['moraine', 'moraine.py', 'moraine_version.py']) {
    if (!fs.lstatSync(path.join(root, name)).isFile()) throw new Error('SDK files must be regular files.');
  }
  fs.accessSync(command, fs.constants.X_OK);
  return { root, command };
}

function serverEnvironment(env) {
  const result = { PYTHONDONTWRITEBYTECODE: '1', PYTHONNOUSERSITE: '1' };
  for (const key of ['LANG', 'LC_ALL', 'LC_CTYPE', 'TMPDIR']) {
    if (typeof env[key] === 'string') result[key] = env[key];
  }
  result.PATH = (env.PATH || '').split(path.delimiter).filter(p => path.isAbsolute(p)).join(path.delimiter);
  return result;
}

module.exports = { localWorkspace, resolveSdk, serverEnvironment };

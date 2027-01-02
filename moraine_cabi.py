"""Offline inspection of scalar C ABI bundles. No library is loaded."""
import argparse
import json
import os
from pathlib import Path
import re
import sys

from moraine_packages import NAME, VERSION, canonical, decode_json, digest, require, safe_read

SCALARS = ('i32', 'u32', 'i64', 'u64', 'f32', 'f64')
MAX_LIBRARY = 64 * 1024 * 1024


def validate_exports(exports, prefix):
    require(isinstance(exports, list) and 0 < len(exports) <= 4096, 'invalid export count')
    seen = set()
    for row in exports:
        require(isinstance(row, dict) and set(row) == {'name', 'parameters', 'result'}, 'invalid export')
        name = row['name']
        require(isinstance(name, str) and re.fullmatch('[A-Za-z][A-Za-z0-9_]*', name)
                and name.startswith(prefix + '_') and name != prefix + '_' and name not in seen,
                'invalid or duplicate export name')
        seen.add(name)
        params = row['parameters']
        require(isinstance(params, list) and all(t in SCALARS for t in params)
                and row['result'] in (*SCALARS, 'unit'), 'unsupported C ABI signature')


def inspect_bundle(root, target, pin=None):
    raw = safe_read(root, 'abi.json', 1024 * 1024)
    checksum = digest(raw)
    if pin is not None:
        require(checksum == pin, 'abi.json SHA-256 mismatch')
    info = decode_json(raw)
    fields = {'format','abi','sdk_version','package','package_version','target','source_sha256','exports','files'}
    require(isinstance(info, dict) and set(info) == fields and raw == canonical(info),
            'expected canonical abi.json')
    require(type(info['format']) is int and info['format'] == 1 and info['abi'] == 'moraine-c-scalar-preview',
            'unsupported C ABI bundle')
    require(info['target'] == target, 'bundle target does not match host')
    for key, pattern in [('package', NAME), ('package_version', VERSION), ('sdk_version', VERSION),
                         ('source_sha256', re.compile('[a-f0-9]{64}'))]:
        require(isinstance(info[key], str) and pattern.fullmatch(info[key]), 'invalid ' + key)
    prefix = info['package'].replace('-', '_')
    validate_exports(info['exports'], prefix)
    header = prefix + '.h'
    library = 'lib' + prefix
    files = info['files']
    require(isinstance(files, dict), 'invalid bundle files')
    shared = '.dylib' if '-apple-' in target else '.so'
    library += '.a' if library + '.a' in files else shared
    require(set(files) == {header, library}, 'unexpected bundle filenames')
    with os.scandir(root) as entries:
        for item in entries:
            require(item.name in files or item.name == 'abi.json', 'unexpected bundle contents')
    for name in (header, library):
        data = safe_read(root, name, MAX_LIBRARY if name == library else 1024 * 1024)
        require(data and digest(data) == files[name], 'SHA-256 mismatch: ' + name)
    if library.endswith('.a'):
        require(data.startswith(b'!<arch>\n'), 'expected a regular static archive')
    return info, checksum, library, data


def main(argv, target):
    parser = argparse.ArgumentParser(prog='moraine cabi')
    commands = parser.add_subparsers(dest='action', required=True)
    verify = commands.add_parser('verify')
    verify.add_argument('bundle', type=Path)
    verify.add_argument('--sha256')
    args = parser.parse_args(argv)
    try:
        info, checksum, library, _ = inspect_bundle(args.bundle, target, args.sha256)
        print(json.dumps(dict(info, abi_sha256=checksum, library=library), sort_keys=True))
        return 0
    except (ValueError, OSError) as err:
        print('moraine cabi:', err, file=sys.stderr)
        return 1
